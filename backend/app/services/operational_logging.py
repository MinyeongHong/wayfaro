"""Route templates and bounded metadata only; replace raw Uvicorn access URLs."""
import logging
import time

logger = logging.getLogger("uvicorn.error.wayfaro")
logger.setLevel(logging.INFO)


class SuppressRawAccess(logging.Filter):
    def filter(self, record):
        return False


def install_access_filter():
    access = logging.getLogger("uvicorn.access")
    if not any(isinstance(item, SuppressRawAccess) for item in access.filters):
        access.addFilter(SuppressRawAccess())


def route_label(path):
    if path in {"/api/v1/health", "/api/v1/analyses", "/api/v1/analyses/policy"}:
        return path
    if path.startswith("/api/v1/analyses/"):
        return "/api/v1/analyses/{analysis_id}"
    if path.startswith("/api/v1/tasks/"):
        return "/api/v1/tasks/{task_id}"
    return "other"


class SafeRequestLogMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        started = time.monotonic()
        status = 500

        async def safe_send(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)
        try:
            await self.app(scope, receive, safe_send)
        finally:
            method = scope.get("method")
            if method not in {"GET", "POST", "DELETE", "HEAD", "OPTIONS"}:
                method = "OTHER"
            logger.info("http route=%s method=%s status=%d duration_ms=%d",
                        route_label(scope["path"]), method, status,
                        int((time.monotonic() - started) * 1000))
