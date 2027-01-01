import structlog
from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from sqlalchemy import select

from app.core.errors import NotFound
from app.db import Db
from app.modules.payments.gateway import DEMO_INTENT, demo_mode, verify_webhook
from app.modules.payments.models import Payment
from app.modules.payments.public import Payments

router = APIRouter(tags=["payments"])
log = structlog.get_logger()


@router.post("/webhooks/stripe")
async def stripe_webhook(request: Request, db: Db):
    """An error answer makes Stripe retry for up to three days, so a database outage here
    loses nothing."""
    payload = await request.body()
    event = verify_webhook(payload, request.headers.get("stripe-signature"))
    outcome = await run_in_threadpool(Payments(db).handle_event, event)
    log.info("stripe_event", type=event["type"], outcome=outcome)
    return {"outcome": outcome}


class DemoOutcome(BaseModel):
    paid: bool


def _demo_payment(db, session_id: str) -> Payment:
    payment = db.scalar(select(Payment).where(Payment.session_id == session_id))
    if not demo_mode() or payment is None:
        raise NotFound("Payment not found.")
    return payment


@router.get("/public/demo-pay/{session_id}")
def demo_payment(session_id: str, db: Db):
    p = _demo_payment(db, session_id)
    return {"amount_cents": p.amount_cents, "status": p.status, "return_url": p.return_url}


@router.post("/public/demo-pay/{session_id}", status_code=204)
def finish_demo_payment(session_id: str, data: DemoOutcome, db: Db):
    """Development and demos: stands in for the customer paying, or giving up, on Stripe's page."""
    p = _demo_payment(db, session_id)
    if data.paid:
        Payments(db).paid(session_id, f"{DEMO_INTENT}{p.id}", p.amount_cents, None)
    else:
        Payments(db).expired(session_id)
