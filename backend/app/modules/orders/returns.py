"""Returns: asked for, approved or declined, then checked in and refunded."""

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.errors import AppError, Conflict, NotFound
from app.core.money import dollars
from app.core.numbering import next_number
from app.modules.inventory.public import Inventory
from app.modules.notifications.public import Notifier
from app.modules.orders.common import OrderMailer, load_order, note
from app.modules.orders.domain import DONE, PricedLine, refund_for, return_deadline
from app.modules.orders.models import Order, Return, ReturnItem
from app.modules.payments.public import Payments
from app.modules.store.public import address_lines, get_store, store_today


class Returns:
    def __init__(
        self,
        db: Session,
        inventory: Inventory | None = None,
        payments: Payments | None = None,
        mailer: OrderMailer | None = None,
        notifier: Notifier | None = None,
    ):
        self.db = db
        self.inventory = inventory or Inventory(db)
        self.payments = payments or Payments(db)
        self.mailer = mailer or OrderMailer(db)
        self.notifier = notifier or Notifier(db)

    def returnable(self, order: Order) -> dict[int, int]:
        """order item id -> how many haven't been returned or asked about yet."""
        taken = dict(
            self.db.execute(
                select(ReturnItem.order_item_id, func.sum(ReturnItem.quantity))
                .join(Return, Return.id == ReturnItem.return_id)
                .where(Return.order_id == order.id, Return.status != "rejected")
                .group_by(ReturnItem.order_item_id)
            ).all()
        )
        return {i.id: i.quantity - int(taken.get(i.id, 0)) for i in order.items}

    def customer_can_ask(self, order: Order) -> bool:
        deadline = return_deadline(
            order.delivered_at or order.shipped_at, get_store(self.db).return_window_days
        )
        return order.status in DONE and deadline is not None and datetime.now(UTC) <= deadline

    def request(self, order: Order, items: dict[int, int], reason: str, *, user=None) -> Return:
        order = load_order(self.db, id=order.id, lock=True)
        if order.status not in DONE:
            raise Conflict("This order hasn't shipped yet. Cancel it instead.")
        if user is None and not self.customer_can_ask(order):
            raise Conflict(
                "The return period for this order has ended. Please contact us.", code="too_late"
            )
        left = self.returnable(order)
        if not items or any(not 0 < n <= left.get(i, 0) for i, n in items.items()):
            raise AppError("Check the items and quantities to return.", status_code=422)
        ret = Return(
            number=next_number(self.db, "return", "RMA", store_today(get_store(self.db)).year),
            order_id=order.id, reason=reason,
            items=[ReturnItem(order_item_id=i, quantity=n) for i, n in items.items()],
        )  # fmt: skip
        self.db.add(ret)
        self.db.flush()
        note(
            self.db,
            order,
            f"Return {ret.number} requested.",
            public=True,
            user_id=user.id if user else None,
        )
        if user is None:
            self.notifier.tell_store(
                f"Return request for order {order.number}",
                f"{order.name} wrote:\n\n{reason}",
                "/admin/returns",
            )
        return ret

    def _load(self, return_id: int, allowed: tuple[str, ...]) -> tuple[Return, Order]:
        ret = self.db.scalar(
            select(Return).where(Return.id == return_id).with_for_update(of=Return)
        )
        if ret is None:
            raise NotFound("Return not found.")
        if ret.status not in allowed:
            raise Conflict(f"This return is already {ret.status}.")
        return ret, load_order(self.db, id=ret.order_id, lock=True)

    def approve(self, return_id: int, instructions: str | None, user) -> None:
        ret, order = self._load(return_id, ("requested",))
        default = "Send it to:\n" + "\n".join(
            [get_store(self.db).name, *address_lines(get_store(self.db))]
        )
        ret.status, ret.answer = "approved", instructions or default
        note(self.db, order, f"Return {ret.number} approved.", public=True, user_id=user.id)
        self.mailer.send(
            "return_approved", order, return_number=ret.number, instructions=ret.answer
        )

    def reject(self, return_id: int, reason: str, user) -> None:
        ret, order = self._load(return_id, ("requested", "approved"))
        ret.status, ret.answer = "rejected", reason
        note(self.db, order, f"Return {ret.number} declined.", public=True, user_id=user.id)
        self.mailer.send("return_rejected", order, return_number=ret.number, instructions=reason)

    def suggested_refund(self, ret: Return, order: Order) -> int:
        by_id = {i.id: i for i in order.items}
        lines = [
            PricedLine(
                x.quantity, by_id[x.order_item_id].unit_cents, by_id[x.order_item_id].core_cents
            )
            for x in ret.items
        ]
        full = refund_for(lines, order.goods_cents + order.cores_cents, order.tax_cents or 0)
        return min(full, order.paid_cents - order.refunded_cents)

    def receive(self, return_id: int, resellable: dict[int, bool], refund_cents: int, user) -> None:
        """The items are here and checked: put good ones back on sale, then refund."""
        ret, order = self._load(return_id, ("requested", "approved"))
        by_id = {i.id: i for i in order.items}
        for item in ret.items:
            bought = by_id[item.order_item_id]
            item.resellable = resellable.get(item.id, False)
            self.inventory.take_back(
                bought.part_id, item.quantity, bought.unit_cost_cents or 0,
                order_id=order.id, user_id=user.id, resellable=item.resellable,
            )  # fmt: skip
        ret.status, ret.received_at, ret.refund_cents = "received", datetime.now(UTC), refund_cents
        note(self.db, order, f"Return {ret.number} received.", public=True, user_id=user.id)
        self.db.flush()
        if refund_cents:
            self.payments.refund(order.id, refund_cents, f"Return {ret.number}", user_id=user.id)
        audit.record(
            self.db,
            user=user,
            action="return.received",
            entity_type="order",
            entity_id=order.id,
            details={"return": ret.number, "refund": dollars(refund_cents)},
        )
