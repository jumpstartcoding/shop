"""Pieces every order use case needs: loading with a lock, the timeline, emails."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.errors import NotFound
from app.core.money import dollars
from app.modules.notifications.public import Notifier
from app.modules.orders.models import Order, OrderEvent
from app.modules.store.public import address_lines, get_store


def load_order(
    db: Session, *, id: int | None = None, token: str | None = None, lock=False
) -> Order:
    q = select(Order).where(Order.id == id if id is not None else Order.public_token == token)
    if lock:
        q = q.with_for_update(of=Order).execution_options(populate_existing=True)
    order = db.scalar(q)
    if order is None:
        raise NotFound("Order not found.")
    return order


def note(
    db: Session, order: Order, message: str, *, public=False, user_id: int | None = None
) -> None:
    db.add(OrderEvent(order_id=order.id, message=message, public=public, user_id=user_id))


def order_url(order: Order) -> str:
    return f"{get_settings().public_base_url.rstrip('/')}/order/{order.public_token}"


def ship_to_lines(order: Order) -> list[str]:
    return [
        x for x in (
            order.name, order.ship_line1, order.ship_line2,
            f"{order.ship_city}, {order.ship_state} {order.ship_postal_code}",
        ) if x
    ]  # fmt: skip


class OrderMailer:
    """Turns an order into the words an email template needs."""

    def __init__(self, db: Session, notifier: Notifier | None = None):
        self.db = db
        self.notifier = notifier or Notifier(db)

    def send(self, template: str, order: Order, **extra) -> None:
        context = {
            "first_name": order.first_name,
            "order_number": order.number,
            "link": order_url(order),
        }
        self.notifier.send(template, order.email, context | extra, entity=("order", order.id))

    def confirmed(self, order: Order) -> None:
        self.send(
            "order_confirmed", order, items=self.items(order), totals=self._totals(order),
            delivery="We're shipping to:\n" + "\n".join(ship_to_lines(order))
            if order.method == "ship"
            else "We'll email you when it's ready to pick up.",
        )  # fmt: skip

    def ready(self, order: Order) -> None:
        store = get_store(self.db)
        lines = ["Pick up at:", *address_lines(store), store.pickup_instructions or ""]
        self.send("order_ready", order, pickup="\n".join(x for x in lines if x))

    @staticmethod
    def items(order: Order) -> str:
        return "\n".join(
            f"{i.quantity} x {i.name} ({dollars(i.unit_cents * i.quantity)})" for i in order.items
        )

    @staticmethod
    def _totals(order: Order) -> str:
        rows = [("Parts", order.goods_cents)]
        if order.cores_cents:
            rows.append(("Core deposits", order.cores_cents))
        if order.method == "ship":
            rows.append(("Shipping", order.shipping_cents))
        rows += [("Sales tax", order.tax_cents or 0), ("Total", order.total_cents)]
        return "\n".join(f"{label}: {dollars(cents)}" for label, cents in rows)
