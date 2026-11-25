"""Request frequency only. Independent commits prevent quota rollback on admission failure."""
import hashlib
import hmac
import ipaddress
from datetime import timedelta
from fastapi import HTTPException
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session
from app.config import settings
from app.models.core import RequestRateEvent

RATE_LOCK = 723914603


def subject_hash(kind, value):
    secret = settings.request_limit_secret
    if secret is None or len(secret.get_secret_value()) < 32:
        raise HTTPException(503, "Request limiting is not configured")
    return hmac.new(secret.get_secret_value().encode(), f"{kind}:{value}".encode(), hashlib.sha256).hexdigest()


def network_subject(request):
    # Do not trust X-Forwarded-For/X-Real-IP. The server must disable proxy headers
    # or accept them only from explicitly trusted deployment proxies.
    host = request.client.host if request.client else "unknown"
    try:
        address = ipaddress.ip_address(host)
        # IPv6 privacy addresses within one /64 share a quota.
        host = str(ipaddress.ip_network(f"{address}/64", strict=False)) if address.version == 6 else str(address)
    except ValueError:
        host = "unknown"
    return subject_hash("network", host)


def enforce_request_limit(engine, request, owner):
    subjects = [(network_subject(request), settings.request_network_limit)]
    if owner is not None:
        subjects.append((subject_hash("session", str(owner.id)), settings.request_session_limit))
    try:
        with Session(engine) as db, db.begin():
            db.execute(text("SET LOCAL lock_timeout = '5s'"))
            db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": RATE_LOCK})
            now = db.scalar(select(func.clock_timestamp()))
            since = now - timedelta(seconds=settings.request_window_seconds)
            for subject, limit in subjects:
                count = db.scalar(select(func.count()).select_from(RequestRateEvent).where(
                    RequestRateEvent.subject_hash == subject, RequestRateEvent.created_at > since))
                if count >= limit:
                    raise HTTPException(429, "Request frequency limit reached",
                                        headers={"Retry-After": str(settings.request_window_seconds)})
            db.add_all(RequestRateEvent(subject_hash=subject, created_at=now) for subject, _ in subjects)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, "Request limiting is unavailable") from None


def cleanup_rate_events(session_factory):
    with session_factory.begin() as db:
        now = db.scalar(select(func.clock_timestamp()))
        db.execute(delete(RequestRateEvent).where(
            RequestRateEvent.created_at < now - timedelta(seconds=settings.request_window_seconds + 600)))
