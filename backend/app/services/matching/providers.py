"""Small server-side provider selection and consent policy; no automatic fallback."""
from app.config import settings
from .llm import GeminiMatchLLM, MatchError
from .schemas import POLICY_VERSION, CLAUDE_POLICY_VERSION


def provider_name():
    if settings.llm_provider not in ('gemini', 'claude'):
        raise MatchError('LLM_INVALID_PROVIDER')
    return settings.llm_provider


def provider_model():
    return (settings.gemini_model if provider_name() == 'gemini' else settings.claude_model).strip()


def ensure_configured(model=None):
    provider = provider_name()
    key = settings.gemini_api_key if provider == 'gemini' else settings.claude_api_key
    chosen = provider_model() if model is None else model.strip()
    if key is None or not key.get_secret_value().strip() or not chosen:
        raise MatchError('LLM_NOT_CONFIGURED')
    if ((provider == 'claude' and not chosen.startswith('claude-'))
            or (provider == 'gemini' and chosen.startswith('claude-'))):
        raise MatchError('LLM_INVALID_MODEL')


def provider_policy():
    if provider_name() == 'gemini':
        return {'policy_version': POLICY_VERSION, 'provider': 'Gemini',
            'notice': 'CV와 JD 원문이 비교 분석을 위해 Google Gemini API로 전송됩니다. 입력과 결과는 지정된 기간 동안만 임시 보관하며 영구 저장하지 않습니다.',
            'provider_retention_notice': 'Google Gemini의 데이터 사용·보관은 계정·서비스 이용 조건에 따라 달라집니다. 무보관이나 학습 제외를 보장하지 않습니다. 외부 전송은 삭제 요청으로 취소할 수 없습니다.',
            'provider_policy_url': 'https://ai.google.dev/gemini-api/terms'}
    return {'policy_version': CLAUDE_POLICY_VERSION, 'provider': 'Claude',
        'notice': 'Your CV and job description are sent to the Claude API for comparison. Inputs and results are kept temporarily for the stated period, not saved permanently.',
        'provider_retention_notice': 'Claude API data use and retention depend on your account and service terms. Zero retention and exclusion from training are not guaranteed. Deleting your analysis cannot undo an external transfer.',
        'provider_policy_url': 'https://privacy.claude.com/'}


def create_match_llm(client=None, *, budget=None, operation='cv_compare', before_request=None, model=None):
    ensure_configured(model)
    if provider_name() == 'gemini':
        adapter = GeminiMatchLLM(client, budget=budget, operation=operation, before_request=before_request)
    else:
        from .claude import ClaudeMatchLLM
        adapter = ClaudeMatchLLM(client, budget=budget, operation=operation, before_request=before_request)
    if model is not None:
        adapter.model = model.strip()
    return adapter
