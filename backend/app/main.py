import time
import uuid

import structlog
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.config import get_settings
from app.container import wire
from app.core.errors import install_error_handlers
from app.core.security import tokens_match
from app.db import get_engine
from app.logging_setup import configure_logging
from app.modules.catalog.api import router as catalog
from app.modules.identity.api import router as identity
from app.modules.inventory.api import router as inventory
from app.modules.notifications.api import router as notifications
from app.modules.orders.api import router as orders
from app.modules.payments.api import router as payments
from app.modules.reporting.api import router as reporting
from app.modules.shipping.api import router as shipping
from app.modules.staff.api import router as staff
from app.modules.store.api import router as store
from app.modules.web.api import router as web

log = structlog.get_logger()

API_PREFIX = "/api"


# The part after these is a secret (an order link, a webhook key), so it stays out of logs.
_SECRET_PATHS = ("/api/public/orders/", "/api/public/unsubscribe/", "/api/webhooks/shippo/")


def _safe_path(path: str) -> str:
    for prefix in _SECRET_PATHS:
        if path.startswith(prefix):
            rest = path[len(prefix) :].split("/", 1)
            return prefix + "***" + (f"/{rest[1]}" if len(rest) > 1 else "")
    return path


def create_app() -> FastAPI:
    cfg = get_settings()
    wire()
    configure_logging(cfg.log_level, json=cfg.environment != "development")

    app = FastAPI(
        title="Parts store API",
        version="1.0.0",
        description="Online auto parts store: catalog, stock, orders, shipping, and email.",
        # The API description is for developers; the live site doesn't publish it.
        docs_url=None if cfg.is_production else f"{API_PREFIX}/docs",
        redoc_url=None,
        openapi_url=None if cfg.is_production else f"{API_PREFIX}/openapi.json",
    )
    install_error_handlers(app)

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = request.headers.get("x-amz-cf-id") or uuid.uuid4().hex
        structlog.contextvars.bind_contextvars(request_id=request_id)
        secret = cfg.origin_secret.get_secret_value()
        if secret and not tokens_match(request.headers.get("x-origin-secret"), secret):
            # Only CloudFront knows this header; direct hits on the Function URL are refused.
            return JSONResponse(
                status_code=403, content={"error": {"code": "forbidden", "message": "Forbidden."}}
            )
        start = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Request-Id"] = request_id
        response.headers.setdefault("Cache-Control", "no-store")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        log.info(
            "request",
            method=request.method,
            path=_safe_path(request.url.path),
            status=response.status_code,
            ms=round((time.perf_counter() - start) * 1000, 1),
        )
        structlog.contextvars.clear_contextvars()
        return response

    @app.get(f"{API_PREFIX}/health", tags=["health"])
    def health():
        db_ok = True
        try:
            with get_engine().connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception:
            log.exception("health_db_failed")
            db_ok = False
        status = 200 if db_ok else 503
        return JSONResponse(
            status_code=status, content={"status": "ok" if db_ok else "degraded", "database": db_ok}
        )

    for module in (
        identity, staff, store, notifications, catalog, inventory, orders, payments, shipping, reporting,
    ):  # fmt: skip
        app.include_router(module, prefix=API_PREFIX)
    app.include_router(web)

    return app


app = create_app()
