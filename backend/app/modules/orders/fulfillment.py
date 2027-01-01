"""Staff moving a paid order out of the door, or calling it off."""

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core import audit
from app.core.errors import AppError, Conflict
from app.core.money import dollars
from app.modules.inventory.public import Inventory
from app.modules.orders.common import OrderMailer, load_order, note
from app.modules.orders.domain import check_move
from app.modules.orders.models import Order
from app.modules.payments.public import Payments
from app.modules.shipping.public import Parcel, Rate, ShipAddress, Shipping
from app.modules.store.public import get_store


class Fulfillment:
    def __init__(
        self,
        db: Session,
        inventory: Inventory | None = None,
        shipping: Shipping | None = None,
        payments: Payments | None = None,
        mailer: OrderMailer | None = None,
    ):
        self.db = db
        self.inventory = inventory or Inventory(db)
        self.shipping = shipping or Shipping(db)
        self.payments = payments or Payments(db)
        self.mailer = mailer or OrderMailer(db)

    def _move(self, order_id: int, new: str) -> Order:
        order = load_order(self.db, id=order_id, lock=True)
        check_move(order.status, new)
        order.status = new
        return order

    def _need(self, order: Order, method: str) -> None:
        if order.method != method:
            raise Conflict(
                "This order is for store pickup."
                if method == "ship"
                else "This order needs shipping."
            )

    def pack(self, order_id: int, user) -> None:
        order = self._move(order_id, "packed")
        note(self.db, order, "Packed.", user_id=user.id)

    # ------------------------------------------------------------------ shipping

    def rates(self, order_id: int, parcel: Parcel) -> list[Rate]:
        order = load_order(self.db, id=order_id)
        self._need(order, "ship")
        return self.shipping.rates(self._sender(), self._recipient(order), parcel)

    def buy_label(self, order_id: int, rate_id: str, user) -> None:
        order = load_order(self.db, id=order_id, lock=True)
        self._need(order, "ship")
        if order.status not in ("processing", "packed"):
            raise Conflict("Labels are for orders that haven't shipped yet.")
        s = self.shipping.buy_label(order.id, rate_id)
        cost = f" for {dollars(s.cost_cents)}" if s.cost_cents is not None else ""
        note(
            self.db, order, f"{s.carrier} label bought{cost}: {s.tracking_number}", user_id=user.id
        )
        audit.record(
            self.db,
            user=user,
            action="label.bought",
            entity_type="order",
            entity_id=order.id,
            details={"carrier": s.carrier, "cost_cents": s.cost_cents},
        )

    def void_label(self, order_id: int, user) -> None:
        order = load_order(self.db, id=order_id, lock=True)
        if order.status not in ("processing", "packed"):
            raise Conflict("The order has already shipped.")
        self.shipping.void(order.id)
        note(self.db, order, "Label voided.", user_id=user.id)

    def ship(
        self, order_id: int, user, carrier: str | None = None, tracking: str | None = None
    ) -> None:
        """Hand the box to the carrier. Uses the label we bought, or a number typed in."""
        order = self._move(order_id, "shipped")
        self._need(order, "ship")
        if carrier and tracking:
            s = self.shipping.enter_tracking(order.id, carrier, tracking)
        else:
            s = self.shipping.shipment(order.id)
            if s is None:
                raise AppError(
                    "Buy a label or enter the carrier and tracking number first.", status_code=422
                )
        self._leave_stock(order, user)
        order.shipped_at = datetime.now(UTC)
        note(
            self.db,
            order,
            f"Shipped with {s.carrier}, tracking {s.tracking_number}.",
            public=True,
            user_id=user.id,
        )
        self.mailer.send("order_shipped", order, carrier=s.carrier, tracking=s.tracking_number)

    def delivered(self, order_id: int, user) -> None:
        """By hand, when the carrier doesn't report it."""
        order = load_order(self.db, id=order_id, lock=True)
        self._need(order, "ship")
        check_move(order.status, "delivered")
        order.status, order.delivered_at = "delivered", datetime.now(UTC)
        note(self.db, order, "Delivered.", public=True, user_id=user.id)

    # ------------------------------------------------------------------ pickup

    def ready(self, order_id: int, user) -> None:
        order = self._move(order_id, "ready")
        self._need(order, "pickup")
        note(self.db, order, "Ready for pickup.", public=True, user_id=user.id)
        self.mailer.ready(order)

    def picked_up(self, order_id: int, user) -> None:
        order = load_order(self.db, id=order_id, lock=True)
        self._need(order, "pickup")
        check_move(order.status, "delivered")
        self._leave_stock(order, user)
        order.status = "delivered"
        order.shipped_at = order.delivered_at = datetime.now(UTC)
        note(self.db, order, "Picked up.", public=True, user_id=user.id)

    # ------------------------------------------------------------------ cancel

    def cancel(self, order_id: int, *, user=None, reason: str | None = None) -> None:
        """Before it leaves the building. Refunds everything and frees the stock."""
        order = load_order(self.db, id=order_id, lock=True)
        if user is None and (order.status != "processing" or self.shipping.shipment(order.id)):
            raise Conflict(
                "We've already packed this order, so it can't be cancelled here. Contact us, or "
                "return it once it arrives.",
                code="too_late",
            )
        check_move(order.status, "cancelled")
        self.shipping.void(order.id)
        order.status, order.cancelled_at = "cancelled", datetime.now(UTC)
        self.inventory.release(order.id)
        who = "Cancelled by the store." if user else "Cancelled by the customer."
        note(self.db, order, who, public=True, user_id=user.id if user else None)
        if reason:
            note(self.db, order, f"Reason: {reason}", user_id=user.id if user else None)
        self.db.flush()
        left = self.payments.refundable(order.id)
        if left:
            # Last, so a refused refund undoes the cancellation too.
            self.payments.refund(
                order.id,
                left,
                reason or "Order cancelled",
                user_id=user.id if user else None,
                notify=False,
            )
        refund_note = (
            f"We've refunded {dollars(left)} to your original payment method. Banks usually take "
            "5 to 10 business days to show it."
            if left
            else ""
        )
        self.mailer.send("order_cancelled", order, refund_note=refund_note)
        audit.record(
            self.db,
            user=user,
            actor=None if user else "customer",
            action="order.cancelled",
            entity_type="order",
            entity_id=order.id,
            details={"refunded_cents": left},
        )

    # ------------------------------------------------------------------ helpers

    def _leave_stock(self, order: Order, user) -> None:
        costs = self.inventory.fulfill(order.id, user.id)
        for item in order.items:
            item.unit_cost_cents = costs.get(item.part_id, 0)

    def _sender(self) -> ShipAddress:
        s = get_store(self.db)
        if not (s.address_line1 and s.city and s.state and s.postal_code and s.phone):
            raise AppError(
                "Add the store's address and phone in Settings first; carriers require them.",
                status_code=422,
            )
        return ShipAddress(
            s.name,
            s.address_line1,
            s.address_line2,
            s.city,
            s.state,
            s.postal_code,
            s.phone,
            s.email,
        )

    @staticmethod
    def _recipient(o: Order) -> ShipAddress:
        return ShipAddress(
            o.name,
            o.ship_line1,
            o.ship_line2,
            o.ship_city,
            o.ship_state,
            o.ship_postal_code,
            o.phone,
        )
