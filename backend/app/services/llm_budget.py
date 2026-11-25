"""PostgreSQL reservations count HTTP attempts, never documents or logical jobs."""
import re
from datetime import timedelta
from sqlalchemy import delete, func, select, text
from app.config import settings
from app.db.session import SessionLocal
from app.models.core import LLMCallReservation

BUDGET_LOCK = 723914604


class CallBudgetError(Exception):
    """Only locally defined error codes may cross the provider boundary."""
    def __init__(self, code):
        super().__init__(code)
        self.code = code


class PostgresCallBudget:
    def __init__(self, session_factory=SessionLocal):
        self.sessions = session_factory

    def reserve(self, *, operation, model, output_tokens):
        if not settings.llm_calls_enabled:
            raise CallBudgetError("LLM_CALLS_DISABLED")
        if (not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", operation)
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", model)
                or type(output_tokens) is not int or not 0 < output_tokens <= settings.llm_max_output_tokens):
            raise CallBudgetError("LLM_INVALID_RESERVATION")
        try:
            with self.sessions.begin() as db:
                db.execute(text("SET LOCAL lock_timeout = '5s'"))
                db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": BUDGET_LOCK})
                now = db.scalar(select(func.clock_timestamp()))
                recent = LLMCallReservation.created_at > now - timedelta(hours=24)
                daily = db.scalar(select(func.count()).select_from(LLMCallReservation).where(recent))
                minute = db.scalar(select(func.count()).select_from(LLMCallReservation).where(
                    LLMCallReservation.created_at > now - timedelta(minutes=1)))
                tokens = db.scalar(select(func.coalesce(func.sum(LLMCallReservation.reserved_output_tokens), 0)).where(recent))
                active = db.scalar(select(func.count()).select_from(LLMCallReservation).where(
                    recent, LLMCallReservation.state == "reserved"))
                if (daily >= settings.llm_calls_per_day or minute >= settings.llm_calls_per_minute
                        or tokens + output_tokens > settings.llm_daily_output_token_budget):
                    raise CallBudgetError("LLM_BUDGET_EXCEEDED")
                if active >= settings.llm_max_in_flight:
                    raise CallBudgetError("LLM_CONCURRENCY_LIMIT")
                reservation = LLMCallReservation(operation=operation, model=model,
                    reserved_output_tokens=output_tokens, created_at=now)
                db.add(reservation)
                db.flush()
                reservation_id = reservation.id
            # Commit BEFORE any network I/O, including retries after ambiguous failures.
            return reservation_id
        except CallBudgetError:
            raise
        except Exception:
            raise CallBudgetError("LLM_BUDGET_UNAVAILABLE") from None

    def finish(self, reservation_id, *, http_status=None):
        with self.sessions.begin() as db:
            reservation = db.get(LLMCallReservation, reservation_id, with_for_update=True)
            if reservation is not None and reservation.state == "reserved":
                reservation.state = "responded" if http_status is not None else "unknown"
                reservation.http_status = http_status
                reservation.finished_at = db.scalar(select(func.clock_timestamp()))
        # Never refund the count or output allowance, even on a timeout or rejection.


def cleanup_call_reservations(session_factory):
    # Non-content operational records only; never delete within the 24-hour budget.
    with session_factory.begin() as db:
        now = db.scalar(select(func.clock_timestamp()))
        db.execute(delete(LLMCallReservation).where(
            LLMCallReservation.created_at < now - timedelta(days=7)))
