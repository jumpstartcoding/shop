import structlog
from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool

from app.config import get_settings
from app.core.errors import NotFound
from app.core.security import tokens_match
from app.db import Db
from app.modules.shipping.public import Shipping

router = APIRouter(tags=["shipping"])
log = structlog.get_logger()


@router.post("/webhooks/shippo/{token}")
async def shippo_webhook(token: str, request: Request, db: Db):
    """Shippo doesn't sign its webhooks, so the secret is part of the address. The worst a
    forged call could do is move a tracking status; it can't touch money or stock."""
    if not tokens_match(token, get_settings().shippo_webhook_token.get_secret_value()):
        raise NotFound("Not found.")
    try:
        body = await request.json()
    except ValueError:
        return {"outcome": "ignored"}
    data = (body.get("data") if isinstance(body, dict) else None) or {}
    number = data.get("tracking_number")
    status = (data.get("tracking_status") or {}).get("status")
    if body.get("event") != "track_updated" or not number or not status:
        return {"outcome": "ignored"}
    outcome = await run_in_threadpool(Shipping(db).track, str(number), str(status))
    log.info("tracking_update", status=status, outcome=outcome)
    return {"outcome": outcome}
