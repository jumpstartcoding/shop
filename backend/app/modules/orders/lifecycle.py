"""What happens to an order when money or the carrier says something. Implements the
listener interfaces that the payments and shipping modules call."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.money import dollars
from app.core.numbering import next_number
from app.modules.inventory.public import Inventory
from app.modules.notifications.public import Notifier
from app.modules.orders.common import OrderMailer, load_order, note
from app.modules.orders.domain import check_move
from app.modules.orders.models import Customer, EmailOptOut, Order
from app.modules.payments.public import Paid
from app.modules.store.public import get_store, store_today


class OrderLifecycle:
    def __init__(
        self,
        db: Session,
        inventory: Inventory | None = None,
        mailer: OrderMailer | None = None,
        notifier: Notifier | None = None,
    ):
        self.db = db
        self.inventory = inventory or Inventory(db)
        self.mailer = mailer or OrderMailer(db)
        self.notifier = notifier or Notifier(db)

    # ------------------------------------------------------------------ PaymentListener

    def on_paid(self, order_id: int, paid: Paid) -> None:
        order = load_order(self.db, id=order_id, lock=True)
        check_move(order.status, "processing")
        store = get_store(self.db)
        if paid.tax_cents is not None:
            order.tax_cents = paid.tax_cents
            order.total_cents += paid.tax_cents
        order.tax_cents = order.tax_cents or 0
        order.status, order.paid_cents = "processing", paid.amount_cents
        order.placed_at = datetime.now(UTC)
        order.number = next_number(self.db, "order", "SO", store_today(store).year)
        order.customer_id = self._customer(order)
        note(self.db, order, f"Order placed. {dollars(paid.amount_cents)} paid.", public=True)
        if paid.amount_cents != order.total_cents:
            self._flag(
                order, f"Stripe collected {dollars(paid.amount_cents)} but the order comes to "
                f"{dollars(order.total_cents)}. Check it before shipping.",
            )  # fmt: skip
        short = self.inventory.commit(order.id)
        if short:
            names = ", ".join(i.name for i in order.items if i.part_id in short)
            self._flag(
                order, f"Paid after the stock hold ran out, and there isn't enough left: {names}. "
                "Find another, or cancel and refund.",
            )  # fmt: skip
        self.db.flush()
        self.mailer.confirmed(order)
        self.notifier.tell_store(
            f"New order {order.number} ({dollars(order.total_cents)})",
            f"{order.name} ordered:\n\n{self.mailer.items(order)}"
            + (f"\n\nNeeds attention: {order.attention}" if order.attention else ""),
            f"/admin/orders/{order.id}",
        )

    def on_expired(self, order_id: int) -> None:
        order = load_order(self.db, id=order_id, lock=True)
        if order.status == "awaiting_payment":
            order.status = "expired"
            self.inventory.release(order.id)

    def on_refunded(
        self, order_id: int, amount_cents: int, note_text: str, *, notify: bool
    ) -> None:
        order = load_order(self.db, id=order_id, lock=True)
        order.refunded_cents += amount_cents
        note(self.db, order, f"Refunded {dollars(amount_cents)}.", public=True)
        if note_text:
            note(self.db, order, f"Refund note: {note_text}")
        self.db.flush()
        if notify:
            self.mailer.send("refund_issued", order, amount=dollars(amount_cents))

    def on_problem(self, order_id: int, message: str) -> None:
        order = load_order(self.db, id=order_id, lock=True)
        self._flag(order, message)
        self.notifier.tell_store(
            f"Order {order.number} needs attention", message, f"/admin/orders/{order.id}"
        )

    # ------------------------------------------------------------------ TrackingListener

    def on_delivered(self, order_id: int) -> None:
        order = load_order(self.db, id=order_id, lock=True)
        if order.status == "shipped":
            order.status, order.delivered_at = "delivered", datetime.now(UTC)
            note(self.db, order, "Delivered.", public=True)

    def on_delivery_problem(self, order_id: int) -> None:
        self.on_problem(order_id, "The carrier reports a delivery problem or a return to sender.")

    # ------------------------------------------------------------------ helpers

    def _flag(self, order: Order, message: str) -> None:
        order.attention = "\n".join(x for x in (order.attention, message) if x)
        note(self.db, order, message)

    def _customer(self, order: Order) -> int:
        """One customer per email address; the newest order's details win."""
        row = (
            insert(Customer)
            .values(email=order.email, name=order.name, phone=order.phone)
            .on_conflict_do_update(
                index_elements=[func.lower(Customer.email)],
                set_={
                    "name": order.name,
                    "phone": func.coalesce(order.phone, Customer.phone),
                    "updated_at": func.now(),
                },
            )
            .returning(Customer.id)
        )
        return self.db.execute(row).scalar_one()


def expire_unpaid(db: Session) -> int:
    """Close orders whose payment page ended long ago. Stripe normally tells us; this covers
    a missed message. A payment that still arrives reopens the order."""
    cutoff = datetime.now(UTC) - timedelta(minutes=get_settings().checkout_minutes + 60)
    ids = db.scalars(
        select(Order.id)
        .where(Order.status == "awaiting_payment", Order.created_at < cutoff)
        .limit(500)
    ).all()
    lifecycle = OrderLifecycle(db)
    for order_id in ids:
        lifecycle.on_expired(order_id)
    return len(ids)


def remind_carts(db: Session) -> int:
    """One reminder, a few hours after an unfinished checkout, only to people who ticked the
    box, and never to someone who has since ordered or unsubscribed."""
    if not get_store(db).cart_reminders:
        return 0
    now = datetime.now(UTC)
    later = (
        select(Order.id)
        .where(func.lower(Order.email) == func.lower(func.coalesce(_unfinished.c.email, "")))
        .where(Order.created_at > _unfinished.c.created_at)
        .exists()
    )
    opted_out = (
        select(EmailOptOut.email)
        .where(EmailOptOut.email == func.lower(_unfinished.c.email))
        .exists()
    )
    rows = db.scalars(
        select(_unfinished.c.id)
        .where(
            _unfinished.c.status == "expired", _unfinished.c.wants_reminder,
            _unfinished.c.reminded_at.is_(None),
            _unfinished.c.created_at.between(now - timedelta(days=2), now - timedelta(hours=3)),
            ~later, ~opted_out,
        ).limit(100)
    ).all()  # fmt: skip
    base = get_settings().public_base_url.rstrip("/")
    for order_id in rows:
        order = load_order(db, id=order_id, lock=True)
        order.reminded_at = now
        OrderMailer(db).send(
            "cart_reminder", order, items=OrderMailer.items(order), link=f"{base}/cart",
            unsubscribe=f"{base}/api/public/unsubscribe/{order.public_token}",
        )  # fmt: skip
    return len(rows)


_unfinished = Order.__table__.alias("unfinished")
