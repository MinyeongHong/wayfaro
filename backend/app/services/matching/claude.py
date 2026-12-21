"""Claude Messages REST adapter; one budgeted request, no fallback or internal retry."""
import copy
import json
import logging
import re

import httpx
from pydantic import ValidationError

from app.config import settings
from app.services.llm_budget import CallBudgetError, PostgresCallBudget
from .llm import MatchError, _retry_after, validation_error_code

logger = logging.getLogger(__name__)


def _claude_schema(schema):
    result = copy.deepcopy(schema.model_json_schema())

    def visit(node):
        if not isinstance(node, dict):
            return
        for key in ('minLength', 'maxLength', 'maxItems', 'minimum', 'maximum',
                    'exclusiveMinimum', 'exclusiveMaximum', 'multipleOf'):
            node.pop(key, None)
        if node.get('minItems') not in (None, 0, 1):
            node.pop('minItems')
        for key in ('properties', '$defs', 'definitions', 'patternProperties'):
            if isinstance(node.get(key), dict):
                for child in node[key].values():
                    visit(child)
        for key in ('items', 'additionalProperties', 'anyOf', 'allOf', 'oneOf', 'prefixItems'):
            child = node.get(key)
            if isinstance(child, list):
                for item in child:
                    visit(item)
            else:
                visit(child)

    visit(result)
    return result


class ClaudeMatchLLM:
    provider = 'claude'

    def __init__(self, client=None, *, budget=None, operation='cv_compare', before_request=None):
        self.client = client
        self.budget = budget if budget is not None else PostgresCallBudget()
        self.operation, self.before_request = operation, before_request
        self.model = settings.claude_model.strip()

    def generate(self, schema, instruction, document):
        key = settings.claude_api_key
        if key is None or not key.get_secret_value().strip() or not self.model:
            raise MatchError('LLM_NOT_CONFIGURED')
        if not re.fullmatch(r'claude-[A-Za-z0-9][A-Za-z0-9._-]{0,120}', self.model):
            raise MatchError('LLM_INVALID_MODEL')
        body = {'model': self.model, 'max_tokens': settings.llm_max_output_tokens,
                'thinking': {'type': 'disabled'}, 'system': instruction,
                'messages': [{'role': 'user', 'content': json.dumps(document, ensure_ascii=False)}],
                'output_config': {'format': {'type': 'json_schema', 'schema': _claude_schema(schema)}}}
        if len(json.dumps(body, ensure_ascii=False).encode('utf-8')) > settings.llm_max_request_bytes:
            raise MatchError('LLM_REQUEST_TOO_LARGE')
        try:
            reservation = self.budget.reserve(operation=self.operation, model=self.model,
                                              output_tokens=settings.llm_max_output_tokens)
        except CallBudgetError as error:
            raise MatchError(error.code) from None

        def finish(status=None):
            try:
                self.budget.finish(reservation, http_status=status)
            except Exception:
                logger.warning('LLM accounting completion unavailable')

        try:
            if self.before_request is not None:
                self.before_request()
            kwargs = {'json': body, 'headers': {'x-api-key': key.get_secret_value(),
                      'anthropic-version': '2026-10-21'}, 'timeout': 120, 'follow_redirects': False}
            if self.client is None:
                with httpx.Client(timeout=httpx.Timeout(120, connect=10), follow_redirects=False) as client:
                    response = client.post('https://api.anthropic.com/v1/messages', **kwargs)
            else:
                response = self.client.post('https://api.anthropic.com/v1/messages', **kwargs)
        except httpx.ReadTimeout:
            finish()
            raise MatchError('LLM_READ_TIMEOUT', retryable=True) from None
        except httpx.TimeoutException:
            finish()
            raise MatchError('LLM_TIMEOUT', retryable=True) from None
        except httpx.RequestError:
            finish()
            raise MatchError('LLM_NETWORK_ERROR', retryable=True) from None
        except Exception:
            finish()
            raise
        finish(response.status_code)
        if not response.is_success:
            raise MatchError('LLM_HTTP_ERROR',
                retryable=response.status_code in (408, 409, 429, 500, 502, 503, 504, 529),
                retry_after=_retry_after(response.headers.get('Retry-After')), http_status=response.status_code)
        try:
            data = response.json()
            reason = data.get('stop_reason')
            if reason == 'refusal':
                raise MatchError('LLM_REFUSED')
            if reason == 'max_tokens':
                raise MatchError('LLM_INCOMPLETE', retryable=True)
            if reason != 'end_turn':
                raise MatchError('LLM_INVALID_OUTPUT', retryable=True)
            parts = []
            for block in data['content']:
                if block.get('type') in ('thinking', 'redacted_thinking'):
                    continue
                if block.get('type') == 'refusal':
                    raise MatchError('LLM_REFUSED')
                if block.get('type') != 'text' or not isinstance(block.get('text'), str):
                    raise MatchError('LLM_INVALID_OUTPUT', retryable=True)
                parts.append(block['text'])
            return schema.model_validate_json(''.join(parts))
        except ValidationError as error:
            raise MatchError(validation_error_code(error), retryable=True) from None
        except (ValueError, TypeError, KeyError, AttributeError):
            raise MatchError('LLM_INVALID_OUTPUT', retryable=True) from None
