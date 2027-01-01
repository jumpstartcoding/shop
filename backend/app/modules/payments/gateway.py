"""The payment provider boundary. Everything that talks to Stripe goes through here.

Customers pay on Stripe's hosted page, and Stripe reports what happened through signed
webhooks. In development and demo mode, with no Stripe key, a pretend provider stands in so the
whole store can be tried.
"""

import json
import secrets
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
from typing import Protocol

import structlog

from app.config import get_settings
from app.core.errors import AppError

log = structlog.get_logger()

# Written into Stripe metadata so events from other tools on the same Stripe account are
# recognized and ignored.
METADATA_SOURCE = "shop-store"
DEMO_INTENT = "demo_pi_"
_SHIPPING_TAX_CODE = "txcd_92010001"


class PaymentsUnavailable(AppError):
    status_code = 409
    code = "payments_unavailable"


class PaymentProviderError(AppError):
    status_code = 502
    code = "payment_provider_error"


class BadWebhook(AppError):
    status_code = 400
    code = "bad_webhook"


@dataclass(frozen=True)
class Address:
    name: str
    line1: str
    line2: str | None
    city: str
    state: str
    postal_code: str


@dataclass(frozen=True)
class Line:
    name: str
    quantity: int
    unit_cents: int


@dataclass(frozen=True)
class CheckoutRequest:
    order_id: int
    reference: str
    email: str
    lines: list[Line]
    shipping_cents: int
    tax_cents: int | None  # None: the provider works it out from tax_address
    tax_address: Address | None
    success_url: str
    cancel_url: str
    expires_at: datetime
    metadata: dict[str, str] = field(default_factory=dict)

    @property
    def amount_before_provider_tax(self) -> int:
        goods = sum(x.quantity * x.unit_cents for x in self.lines)
        return goods + self.shipping_cents + (self.tax_cents or 0)


@dataclass(frozen=True)
class CheckoutSession:
    id: str
    url: str


class Gateway(Protocol):
    def create_checkout(self, req: CheckoutRequest) -> CheckoutSession: ...

    def refund(
        self, *, payment_intent: str, amount_cents: int, idempotency_key: str, note: str
    ) -> str: ...


class StripeGateway:
    def __init__(self, api_key: str, currency: str):
        import stripe

        self._stripe = stripe
        self.currency = currency
        self.client = stripe.StripeClient(api_key, max_network_retries=2)

    def _line(self, name: str, quantity: int, cents: int, tax_code: str | None = None) -> dict:
        product = {"name": name[:250]}
        if tax_code:
            product["tax_code"] = tax_code
        return {
            "quantity": quantity,
            "price_data": {
                "currency": self.currency,
                "unit_amount": cents,
                "tax_behavior": "exclusive",
                "product_data": product,
            },
        }

    def params(self, req: CheckoutRequest) -> dict:
        """The Checkout Session to create. Separate so tests can check it without a network."""
        items = [self._line(x.name, x.quantity, x.unit_cents) for x in req.lines]
        if req.shipping_cents:
            items.append(self._line("Shipping", 1, req.shipping_cents, _SHIPPING_TAX_CODE))
        if req.tax_cents:
            items.append(self._line("Sales tax", 1, req.tax_cents))
        metadata = {"source": METADATA_SOURCE, "order_id": str(req.order_id)}
        return {
            "mode": "payment",
            # Cards, Apple Pay, and Google Pay: paid or not paid within the page, so stock is
            # never held for days waiting on a bank transfer.
            "allowed_payment_method_types": ["card"],
            "line_items": items,
            "metadata": metadata,
            "payment_intent_data": {"metadata": metadata, "description": req.reference},
            "success_url": req.success_url,
            "cancel_url": req.cancel_url,
            "expires_at": int(req.expires_at.timestamp()),
        }

    def create_checkout(self, req: CheckoutRequest) -> CheckoutSession:
        params = self.params(req)
        key = f"order-{req.order_id}-{int(req.expires_at.timestamp())}"
        try:
            if req.tax_cents is None and req.tax_address:
                a = req.tax_address
                address = {
                    "line1": a.line1, "line2": a.line2 or "", "city": a.city, "state": a.state,
                    "postal_code": a.postal_code, "country": "US",
                }  # fmt: skip
                customer = self.client.customers.create(
                    params={
                        "email": req.email, "name": a.name, "address": address,
                        "shipping": {"name": a.name, "address": address},
                        "metadata": {"source": METADATA_SOURCE},
                    },
                    options={"idempotency_key": f"{key}-customer"},
                )  # fmt: skip
                params |= {"customer": customer.id, "automatic_tax": {"enabled": True}}
            else:
                params["customer_email"] = req.email
            s = self.client.checkout.sessions.create(
                params=params, options={"idempotency_key": key}
            )
        except self._stripe.StripeError as exc:
            if getattr(exc, "code", None) == "customer_tax_location_invalid":
                raise AppError(
                    "We couldn't work out sales tax for that address. Check the street, city, "
                    "and ZIP code.",
                    status_code=422,
                    code="bad_address",
                ) from exc
            log.error("stripe_checkout_refused", detail=str(exc)[:300])
            raise PaymentProviderError(
                "The payment page couldn't be opened. No charge was made. Please try again."
            ) from exc
        return CheckoutSession(id=s.id, url=s.url)

    def refund(self, *, payment_intent, amount_cents, idempotency_key, note) -> str:
        try:
            r = self.client.refunds.create(
                params={
                    "payment_intent": payment_intent,
                    "amount": amount_cents,
                    "metadata": {"source": METADATA_SOURCE, "note": note[:400]},
                },
                options={"idempotency_key": idempotency_key},
            )
        except self._stripe.StripeError as exc:
            raise PaymentProviderError(
                "The refund could not be processed. No money was moved. "
                + (
                    getattr(exc, "user_message", None)
                    or "Try again, or refund it in your Stripe dashboard."
                )
            ) from exc
        return r.id

    def webhook_endpoints(self) -> list[dict]:
        """[{"url", "status", "events"}] for the go-live check."""
        try:
            page = self.client.webhook_endpoints.list(params={"limit": 100})
        except self._stripe.StripeError as exc:
            raise PaymentProviderError(
                getattr(exc, "user_message", None) or str(exc) or "Stripe request failed."
            ) from exc
        return [
            {"url": e.url, "status": e.status, "events": list(e.enabled_events or [])}
            for e in page.data
        ]


class DemoGateway:
    """Pretend payments for development and demos. Its "payment page" is /demo-pay in the website."""

    def create_checkout(self, req: CheckoutRequest) -> CheckoutSession:
        sid = f"demo_{secrets.token_urlsafe(16)}"
        base = get_settings().public_base_url.rstrip("/")
        return CheckoutSession(sid, f"{base}/demo-pay/{sid}")

    def refund(self, *, payment_intent, amount_cents, idempotency_key, note) -> str:
        return f"demo_re_{idempotency_key}"[:200]


_override: Gateway | None = None


def set_gateway(gateway: Gateway | None) -> None:
    """Tests swap in a fake gateway here."""
    global _override
    _override = gateway
    _stripe_gateway.cache_clear()


@lru_cache
def _stripe_gateway() -> StripeGateway:
    s = get_settings()
    return StripeGateway(s.stripe_secret_key.get_secret_value(), s.currency)


def demo_mode() -> bool:
    s = get_settings()
    return s.practice_services and not s.stripe_secret_key.get_secret_value()


def get_gateway() -> Gateway:
    if _override is not None:
        return _override
    if get_settings().stripe_configured:
        return _stripe_gateway()
    if demo_mode():
        return DemoGateway()
    raise PaymentsUnavailable("Online payments aren't set up yet. Please call us to order.")


def gateway_for(payment_intent: str) -> Gateway:
    """Who can refund this payment. Practice payments never went through Stripe."""
    return DemoGateway() if payment_intent.startswith(DEMO_INTENT) else get_gateway()


def available() -> bool:
    try:
        get_gateway()
    except PaymentsUnavailable:
        return False
    return True


def verify_webhook(payload: bytes, signature_header: str | None) -> dict:
    """Check Stripe's signature (HMAC-SHA256 over timestamp + raw body, 5-minute tolerance)
    and return the parsed event. Anything unsigned or stale is rejected."""
    import stripe

    secret = get_settings().stripe_webhook_secret.get_secret_value()
    if not secret:
        raise BadWebhook("Webhook secret not configured.")
    if not signature_header:
        raise BadWebhook("Missing signature.")
    try:
        stripe.WebhookSignature.verify_header(payload, signature_header, secret, tolerance=300)
    except stripe.SignatureVerificationError as exc:
        raise BadWebhook("Invalid signature.") from exc
    try:
        event = json.loads(payload)
    except ValueError as exc:
        raise BadWebhook("Invalid payload.") from exc
    if not isinstance(event, dict) or "id" not in event or "type" not in event:
        raise BadWebhook("Invalid event.")
    return event
