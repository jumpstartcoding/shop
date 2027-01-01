"""Taking payments and giving refunds, for the orders module.

Payments knows nothing about orders beyond an id. Whoever cares about money moving implements
PaymentListener and is plugged in by app/container.py, so a second listener or a different
provider needs no change here."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

import structlog
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.errors import Conflict, NotFound
from app.core.money import dollars
from app.modules.payments import gateway as gw
from app.modules.payments.gateway import Address, CheckoutRequest, Gateway, Line, available
from app.modules.payments.models import Payment, ProviderEvent, Refund

log = structlog.get_logger()

# What the Stripe webhook endpoint must send (see docs/PAYMENTS.md).
WEBHOOK_EVENTS = {
    "checkout.session.completed",
    "checkout.session.expired",
    "charge.refunded",
    "charge.dispute.created",
    "refund.failed",
}


@dataclass(frozen=True)
class Paid:
    amount_cents: int
    tax_cents: int | None  # set when the provider worked the tax out
    provider_id: str


class PaymentListener(Protocol):
    def on_paid(self, order_id: int, paid: Paid) -> None: ...
    def on_expired(self, order_id: int) -> None: ...
    def on_refunded(self, order_id: int, amount_cents: int, note: str, *, notify: bool) -> None: ...
    def on_problem(self, order_id: int, message: str) -> None: ...


_listener: Callable[[Session], PaymentListener] | None = None


def set_listener(factory: Callable[[Session], PaymentListener]) -> None:
    global _listener
    _listener = factory


class Payments:
    def __init__(self, db: Session, gateway: Gateway | None = None):
        self.db = db
        self._gateway = gateway

    @property
    def gateway(self) -> Gateway:
        return self._gateway or gw.get_gateway()

    @property
    def listener(self) -> PaymentListener:
        assert _listener is not None, "app.container.wire() has not run"
        return _listener(self.db)

    # ------------------------------------------------------------------ for orders

    def start(self, req: CheckoutRequest) -> str:
        """Open a payment page. Returns its address."""
        session = self.gateway.create_checkout(req)
        self.db.add(
            Payment(
                order_id=req.order_id,
                amount_cents=req.amount_before_provider_tax,
                tax_cents=req.tax_cents,
                session_id=session.id,
                pay_url=session.url,
                return_url=req.success_url,
                expires_at=req.expires_at,
            )
        )
        self.db.flush()
        return session.url

    def pay_url(self, order_id: int) -> str | None:
        """The payment page, while it's still open."""
        p = self._for_order(order_id)
        open_now = p and p.status == "open" and p.expires_at > datetime.now(UTC)
        return p.pay_url if open_now else None

    def refundable(self, order_id: int) -> int:
        p = self._for_order(order_id)
        return p.amount_cents - p.refunded_cents if p and p.status == "paid" else 0

    def refund(
        self,
        order_id: int,
        amount_cents: int,
        note: str,
        *,
        user_id: int | None,
        notify: bool = True,
    ) -> None:
        """Send money back. The payment row is locked, and the key Stripe sees depends on how
        much was refunded before, so a repeated or retried request can't refund twice."""
        p = self._for_order(order_id, lock=True)
        if p is None or p.status != "paid":
            raise Conflict("This order has no payment to refund.")
        left = p.amount_cents - p.refunded_cents
        if not 0 < amount_cents <= left:
            raise Conflict(f"Up to {dollars(left)} can still be refunded.", code="refund_too_large")
        provider = self._gateway or gw.gateway_for(p.payment_intent)
        provider_id = provider.refund(
            payment_intent=p.payment_intent,
            amount_cents=amount_cents,
            idempotency_key=f"refund-{p.id}-{p.refunded_cents}-{amount_cents}",
            note=note,
        )
        self._record_refund(p, amount_cents, note, provider_id, user_id, notify)

    def history(self, order_id: int) -> dict | None:
        p = self._for_order(order_id)
        if p is None:
            return None
        refunds = self.db.scalars(
            select(Refund).where(Refund.payment_id == p.id).order_by(Refund.id)
        )
        return {
            "status": p.status, "amount_cents": p.amount_cents, "refunded_cents": p.refunded_cents,
            "provider_id": p.payment_intent, "paid_at": p.paid_at,
            "refunds": [
                {"amount_cents": r.amount_cents, "note": r.note, "created_at": r.created_at} for r in refunds
            ],
        }  # fmt: skip

    # ------------------------------------------------------------------ what the provider said

    def paid(self, session_id: str, intent: str, amount_cents: int, tax_cents: int | None) -> None:
        p = self.db.scalar(
            select(Payment).where(Payment.session_id == session_id).with_for_update()
        )
        if p is None:
            raise NotFound("Unknown payment.")
        if p.status == "paid":
            return
        p.status, p.payment_intent = "paid", intent
        p.amount_cents, p.paid_at, p.pay_url = amount_cents, datetime.now(UTC), None
        provider_tax = tax_cents if p.tax_cents is None else None
        if provider_tax is not None:
            p.tax_cents = provider_tax
        self.db.flush()
        self.listener.on_paid(p.order_id, Paid(amount_cents, provider_tax, intent))

    def expired(self, session_id: str) -> None:
        p = self.db.scalar(
            select(Payment).where(Payment.session_id == session_id).with_for_update()
        )
        if p and p.status == "open":
            p.status, p.pay_url = "expired", None
            self.listener.on_expired(p.order_id)

    def handle_event(self, event: dict) -> str:
        """Apply one verified webhook event. Saved in the same transaction as its effects, so
        a retry, a replay, or two deliveries at once change things exactly once."""
        kind = event["type"]
        if kind not in WEBHOOK_EVENTS:
            return "ignored"
        obj = (event.get("data") or {}).get("object") or {}
        fresh = self.db.execute(
            insert(ProviderEvent)
            .values(id=event["id"], type=kind)
            .on_conflict_do_nothing()
            .returning(ProviderEvent.id)
        ).scalar()
        if not fresh:
            return "duplicate"
        if kind.startswith("checkout.session."):
            return self._session_event(kind, obj)
        return self._charge_event(kind, obj)

    def _session_event(self, kind: str, obj: dict) -> str:
        if (obj.get("metadata") or {}).get("source") != gw.METADATA_SOURCE:
            return "ignored"
        if not self.db.scalar(select(Payment.id).where(Payment.session_id == obj["id"])):
            log.error("payment_without_order", session=obj["id"])
            return "ignored"
        if kind == "checkout.session.expired":
            self.expired(obj["id"])
        elif obj.get("payment_status") == "paid":
            tax = (obj.get("total_details") or {}).get("amount_tax")
            self.paid(obj["id"], obj["payment_intent"], obj["amount_total"], tax)
        return "ok"

    def _charge_event(self, kind: str, obj: dict) -> str:
        p = self.db.scalar(
            select(Payment)
            .where(Payment.payment_intent == obj.get("payment_intent"))
            .with_for_update()
        )
        if p is None:
            return "ignored"
        if kind == "charge.refunded":
            # Refunds made in the Stripe dashboard show up only here.
            unseen = int(obj.get("amount_refunded") or 0) - p.refunded_cents
            if unseen > 0:
                self._record_refund(p, unseen, "Refunded in Stripe", None, None, True)
        elif kind == "charge.dispute.created":
            self.listener.on_problem(
                p.order_id,
                f"The customer disputed {dollars(obj.get('amount'))} with their bank. Answer it in "
                "your Stripe dashboard before the deadline there.",
            )
        elif kind == "refund.failed":
            self.listener.on_problem(
                p.order_id,
                f"A refund of {dollars(obj.get('amount'))} failed at the bank. Check your Stripe "
                "dashboard and pay the customer another way.",
            )
        return "ok"

    def _record_refund(self, p, amount_cents, note, provider_id, user_id, notify) -> None:
        p.refunded_cents += amount_cents
        self.db.add(
            Refund(
                payment_id=p.id,
                amount_cents=amount_cents,
                note=note[:300],
                provider_id=provider_id,
                user_id=user_id,
            )
        )
        self.db.flush()
        self.listener.on_refunded(p.order_id, amount_cents, note, notify=notify)

    def _for_order(self, order_id: int, lock: bool = False) -> Payment | None:
        q = select(Payment).where(Payment.order_id == order_id)
        if lock:
            q = q.with_for_update().execution_options(populate_existing=True)
        return self.db.scalar(q)


__all__ = [
    "Address",
    "CheckoutRequest",
    "Line",
    "Paid",
    "PaymentListener",
    "Payments",
    "available",
    "set_listener",
]
