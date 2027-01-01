"""Order routes. Shoppers reach an order only through its secret link; staff by role."""

from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from app.config import get_settings
from app.core import audit, ratelimit
from app.core.errors import Conflict, NotFound
from app.core.schemas import Cents, Email, Required, Text
from app.core.usa import State
from app.db import Db
from app.modules.identity.public import (
    CustomerViewer,
    Fulfiller,
    OrderViewer,
    Permission,
    Refunder,
    can,
    client_ip,
)
from app.modules.notifications.public import Notifier
from app.modules.orders import queries
from app.modules.orders.checkout import Buyer, CartLine, CartPricer, PlaceOrder
from app.modules.orders.common import load_order, note, order_url
from app.modules.orders.documents import order_pdf
from app.modules.orders.domain import OPEN
from app.modules.orders.fulfillment import Fulfillment
from app.modules.orders.models import Customer, EmailOptOut, Order
from app.modules.orders.returns import Returns
from app.modules.payments.public import Payments
from app.modules.shipping.public import Parcel, labels_available

router = APIRouter(tags=["orders"])

Method = Literal["ship", "pickup"]
ZIP = Annotated[str, Field(pattern=r"^\d{5}(-\d{4})?$")]
Token = Annotated[str, Field(min_length=20, max_length=64)]


# ------------------------------------------------------------------ shoppers


class CartItem(BaseModel):
    part_id: int
    quantity: Annotated[int, Field(ge=1, le=99)]


class CartIn(BaseModel):
    items: Annotated[list[CartItem], Field(min_length=1, max_length=50)]
    method: Method = "ship"

    @field_validator("items")
    @classmethod
    def one_line_each(cls, v):
        if len({i.part_id for i in v}) != len(v):
            raise ValueError("Each part can be listed once.")
        return v

    def lines(self) -> list[CartLine]:
        return [CartLine(i.part_id, i.quantity) for i in self.items]


class QuoteIn(CartIn):
    state: State | None = None


class ShipTo(BaseModel):
    line1: Required(200, 3)
    line2: Text(200) = None
    city: Required(100, 2)
    state: State
    postal_code: ZIP


class CheckoutIn(CartIn):
    name: Required(160, 2)
    email: Email
    phone: Required(40, 7)  # carriers need it
    address: ShipTo | None = None
    vehicle: Text(160) = None
    note: Text(1000) = None
    wants_reminder: bool = False
    expected_total_cents: Cents
    idempotency_key: Annotated[str, Field(pattern=r"^[A-Za-z0-9-]{16,64}$")]

    @model_validator(mode="after")
    def address_when_shipping(self):
        if self.method == "ship" and self.address is None:
            raise ValueError("Enter the shipping address.")
        return self


@router.post("/public/cart/quote")
def quote(data: QuoteIn, db: Db):
    return CartPricer(db).quote(data.lines(), data.method, data.state)


@router.post("/public/checkout", status_code=201)
def checkout(data: CheckoutIn, request: Request, db: Db):
    ratelimit.hit(db, "checkout", client_ip(request), get_settings().checkouts_per_hour)
    a = data.address if data.method == "ship" else None
    buyer = Buyer(
        name=data.name, email=data.email, phone=data.phone, vehicle=data.vehicle, note=data.note,
        wants_reminder=data.wants_reminder, **(a.model_dump() if a else {}),
    )  # fmt: skip
    return PlaceOrder(db).run(
        data.lines(),
        buyer,
        data.method,
        expected_total=data.expected_total_cents,
        key=data.idempotency_key,
    )


class FindIn(BaseModel):
    email: Email


@router.post("/public/orders/find")
def find_orders(data: FindIn, request: Request, db: Db):
    """Emails the links instead of showing them, and answers the same either way, so nobody
    can learn who our customers are."""
    ratelimit.hit(db, "find-orders", client_ip(request), get_settings().public_submissions_per_hour)
    ratelimit.hit(db, "find-orders-to", data.email.lower(), 3)
    orders = db.scalars(
        select(Order).where(func.lower(Order.email) == data.email.lower(), Order.number.is_not(None))
        .order_by(Order.placed_at.desc()).limit(10)
    ).all()  # fmt: skip
    if orders:
        listing = "\n\n".join(f"{o.number}:\n{order_url(o)}" for o in orders)
        Notifier(db).send("find_orders", orders[0].email, {"items": listing})
    return {"ok": True}


@router.get("/public/orders/{token}")
def order_page(token: Token, db: Db):
    return queries.customer_view(db, load_order(db, token=token))


@router.get("/public/orders/{token}/receipt.pdf")
def receipt(token: Token, db: Db):
    order = load_order(db, token=token)
    return _pdf(order_pdf(db, order, slip=False), f"Receipt-{order.number}")


@router.post("/public/orders/{token}/cancel")
def cancel_own(token: Token, db: Db):
    order = load_order(db, token=token)
    Fulfillment(db).cancel(order.id)
    return queries.customer_view(db, order)


class ReturnLine(BaseModel):
    item_id: int
    quantity: Annotated[int, Field(ge=1, le=99)]


class ReturnIn(BaseModel):
    items: Annotated[list[ReturnLine], Field(min_length=1, max_length=50)]
    reason: Required(2000, 3)

    def wanted(self) -> dict[int, int]:
        return {i.item_id: i.quantity for i in self.items}


@router.post("/public/orders/{token}/returns", status_code=201)
def ask_return(token: Token, data: ReturnIn, db: Db):
    order = load_order(db, token=token)
    Returns(db).request(order, data.wanted(), data.reason)
    return queries.customer_view(db, order)


@router.api_route(
    "/public/unsubscribe/{token}",
    methods=["GET", "POST"],
    response_class=HTMLResponse,
    include_in_schema=False,
)
def unsubscribe(token: Token, request: Request, db: Db):
    """GET shows a button, because mail scanners open links; only the POST (our button, or the
    mail app's one-click unsubscribe) changes anything."""
    page = (
        '<!doctype html><meta name="viewport" content="width=device-width"><title>Email reminders</title>'
        '<body style="font:18px system-ui;max-width:32rem;margin:15vh auto;padding:0 1rem">{}'
    )
    order = load_order(db, token=token)
    if request.method == "GET":
        return page.format(
            "<p>Stop cart reminder emails? You'll still get emails about orders you place.</p>"
            '<form method="post"><button style="font:inherit;padding:.6em 1.2em">Stop reminders</button></form>'
        )
    db.execute(insert(EmailOptOut).values(email=order.email.lower()).on_conflict_do_nothing())
    return page.format("<p>Done. We won't send cart reminders to this address again.</p>")


# ------------------------------------------------------------------ staff


def _view(db, order_id: int, user) -> dict:
    db.flush()
    return queries.staff_view(
        db, load_order(db, id=order_id), money=can(user.role, Permission.COSTS_VIEW)
    ) | {"labels_available": labels_available()}


def _pdf(data: bytes, name: str) -> Response:
    return Response(
        data, media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{name}.pdf"'},
    )  # fmt: skip


@router.get("/orders")
def orders(
    db: Db, _: OrderViewer,
    tab: Literal["open", "to_pack", "to_ship", "ready", "shipped", "done", "cancelled", "all", "attention"] = "open",
    q: Annotated[str | None, Query(max_length=100)] = None, customer_id: int | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
):  # fmt: skip
    return queries.list_orders(db, tab, q, customer_id, page)


@router.get("/orders/{order_id}")
def order_detail(order_id: int, db: Db, user: OrderViewer):
    return _view(db, order_id, user)


@router.get("/orders/{order_id}/packing-slip.pdf")
def packing_slip(order_id: int, db: Db, _: OrderViewer):
    order = load_order(db, id=order_id)
    return _pdf(order_pdf(db, order, slip=True), f"Packing-slip-{order.number}")


@router.post("/orders/{order_id}/pack")
def pack(order_id: int, db: Db, user: Fulfiller):
    Fulfillment(db).pack(order_id, user)
    return _view(db, order_id, user)


Side = Annotated[int, Field(ge=1, le=108)]


class ParcelIn(BaseModel):
    weight_oz: Annotated[int, Field(ge=1, le=150 * 16)]
    length_in: Side
    width_in: Side
    height_in: Side


@router.post("/orders/{order_id}/rates")
def rates(order_id: int, data: ParcelIn, db: Db, _: Fulfiller):
    found = Fulfillment(db).rates(order_id, Parcel(**data.model_dump()))
    return [
        {"id": r.id, "carrier": r.carrier, "service": r.service, "cents": r.cents, "days": r.days}
        for r in found
    ]


class LabelIn(BaseModel):
    rate_id: Required(200)


@router.post("/orders/{order_id}/label")
def buy_label(order_id: int, data: LabelIn, db: Db, user: Fulfiller):
    Fulfillment(db).buy_label(order_id, data.rate_id, user)
    return _view(db, order_id, user)


@router.get("/orders/{order_id}/label")
def label(order_id: int, db: Db, _: Fulfiller):
    url = Fulfillment(db).shipping.label_url(order_id)
    # No address means a practice label, which the dashboard draws itself.
    return {"url": url or f"/admin/orders/{order_id}/sample-label"}


@router.delete("/orders/{order_id}/label")
def void_label(order_id: int, db: Db, user: Fulfiller):
    Fulfillment(db).void_label(order_id, user)
    return _view(db, order_id, user)


class ShipIn(BaseModel):
    carrier: Text(60) = None
    tracking_number: Text(100) = None

    @model_validator(mode="after")
    def both_or_neither(self):
        if bool(self.carrier) != bool(self.tracking_number):
            raise ValueError("Enter both the carrier and the tracking number.")
        return self


@router.post("/orders/{order_id}/ship")
def ship(order_id: int, data: ShipIn, db: Db, user: Fulfiller):
    Fulfillment(db).ship(order_id, user, data.carrier, data.tracking_number)
    return _view(db, order_id, user)


@router.post("/orders/{order_id}/ready")
def ready(order_id: int, db: Db, user: Fulfiller):
    Fulfillment(db).ready(order_id, user)
    return _view(db, order_id, user)


@router.post("/orders/{order_id}/picked-up")
def picked_up(order_id: int, db: Db, user: Fulfiller):
    Fulfillment(db).picked_up(order_id, user)
    return _view(db, order_id, user)


@router.post("/orders/{order_id}/delivered")
def delivered(order_id: int, db: Db, user: Fulfiller):
    Fulfillment(db).delivered(order_id, user)
    return _view(db, order_id, user)


class ReasonIn(BaseModel):
    reason: Text(1000) = None


@router.post("/orders/{order_id}/cancel")
def cancel(order_id: int, data: ReasonIn, db: Db, user: Refunder):
    Fulfillment(db).cancel(order_id, user=user, reason=data.reason)
    return _view(db, order_id, user)


class RefundIn(BaseModel):
    amount_cents: Annotated[int, Field(ge=1, le=100_000_000)]
    reason: Required(300)
    # What the screen showed as already refunded, so a double click can't refund twice.
    refunded_so_far_cents: Cents


@router.post("/orders/{order_id}/refund")
def refund(order_id: int, data: RefundIn, db: Db, user: Refunder):
    """Money back without a return: a late delivery, or an old part (core) sent in."""
    order = load_order(db, id=order_id, lock=True)
    if order.refunded_cents != data.refunded_so_far_cents:
        raise Conflict("A refund was just made on this order. Refresh to see it.")
    Payments(db).refund(order.id, data.amount_cents, data.reason, user_id=user.id)
    audit.record(
        db,
        user=user,
        action="order.refunded",
        entity_type="order",
        entity_id=order.id,
        details={"amount_cents": data.amount_cents, "reason": data.reason},
    )
    return _view(db, order_id, user)


class NoteIn(BaseModel):
    message: Required(2000)


@router.post("/orders/{order_id}/notes")
def add_note(order_id: int, data: NoteIn, db: Db, user: OrderViewer):
    note(db, load_order(db, id=order_id), data.message, user_id=user.id)
    return _view(db, order_id, user)


@router.post("/orders/{order_id}/attention/clear")
def clear_attention(order_id: int, db: Db, user: Fulfiller):
    order = load_order(db, id=order_id, lock=True)
    if order.attention:
        order.attention = None
        note(db, order, "Marked as sorted out.", user_id=user.id)
    return _view(db, order_id, user)


@router.put("/orders/{order_id}/address")
def fix_address(order_id: int, data: ShipTo, db: Db, user: Fulfiller):
    """For typos. The state can't change, because tax and shipping were charged for it."""
    order = load_order(db, id=order_id, lock=True)
    if order.method != "ship" or order.status not in OPEN:
        raise Conflict("The address can only change before the order ships.")
    if data.state != order.ship_state:
        raise Conflict(
            "Tax and shipping were charged for the original state. Cancel this order and have the "
            "customer order again."
        )
    if Fulfillment(db).shipping.shipment(order.id):
        raise Conflict("Void the label first; it has the old address on it.")
    for field, value in data.model_dump().items():
        setattr(order, f"ship_{field}", value)
    note(db, order, "Shipping address corrected.", user_id=user.id)
    return _view(db, order_id, user)


@router.post("/orders/{order_id}/returns", status_code=201)
def staff_return(order_id: int, data: ReturnIn, db: Db, user: Fulfiller):
    Returns(db).request(load_order(db, id=order_id), data.wanted(), data.reason, user=user)
    return _view(db, order_id, user)


@router.get("/returns")
def returns(
    db: Db,
    _: OrderViewer,
    status: Literal["requested", "approved", "rejected", "received"] | None = None,
):
    return queries.list_returns(db, status)


class AnswerIn(BaseModel):
    message: Text(3000) = None


@router.post("/returns/{return_id}/approve", status_code=204)
def approve_return(return_id: int, data: AnswerIn, db: Db, user: Refunder):
    Returns(db).approve(return_id, data.message, user)


class DeclineIn(BaseModel):
    message: Required(3000)


@router.post("/returns/{return_id}/decline", status_code=204)
def decline_return(return_id: int, data: DeclineIn, db: Db, user: Refunder):
    Returns(db).reject(return_id, data.message, user)


class ReceiveIn(BaseModel):
    resellable_item_ids: Annotated[list[int], Field(max_length=50)] = []
    refund_cents: Cents


@router.post("/returns/{return_id}/receive", status_code=204)
def receive_return(return_id: int, data: ReceiveIn, db: Db, user: Refunder):
    Returns(db).receive(
        return_id, dict.fromkeys(data.resellable_item_ids, True), data.refund_cents, user
    )


@router.get("/customers")
def customers(
    db: Db, _: CustomerViewer, q: Annotated[str | None, Query(max_length=100)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
):  # fmt: skip
    return queries.list_customers(db, q, page)


class CustomerNotes(BaseModel):
    notes: Text(5000) = None


@router.patch("/customers/{customer_id}", status_code=204)
def customer_notes(customer_id: int, data: CustomerNotes, db: Db, _: CustomerViewer):
    c = db.get(Customer, customer_id)
    if c is None:
        raise NotFound("Customer not found.")
    c.notes = data.notes
