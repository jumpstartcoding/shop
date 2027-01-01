from collections.abc import Callable
from datetime import UTC, datetime
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, NotFound
from app.modules.shipping.domain import (
    PROGRESS,
    CannotShip,
    RateRules,
    delivery_price,
    tracking_url,
)  # fmt: skip
from app.modules.shipping.gateway import (
    Carrier,
    Parcel,
    Rate,
    ShipAddress,
    get_carrier,
    labels_available,
)  # fmt: skip
from app.modules.shipping.models import Shipment


class TrackingListener(Protocol):
    def on_delivered(self, order_id: int) -> None: ...
    def on_delivery_problem(self, order_id: int) -> None: ...


_listener: Callable[[Session], TrackingListener] | None = None


def set_listener(factory: Callable[[Session], TrackingListener]) -> None:
    global _listener
    _listener = factory


class Shipping:
    """Callers hold the order's row lock, so one order never gets two labels."""

    def __init__(self, db: Session, carrier: Carrier | None = None):
        self.db = db
        self._carrier = carrier

    @property
    def carrier(self) -> Carrier:
        return self._carrier or get_carrier()

    def shipment(self, order_id: int) -> Shipment | None:
        return self.db.scalar(
            select(Shipment).where(Shipment.order_id == order_id, Shipment.status != "voided")
        )

    def rates(self, sender: ShipAddress, to: ShipAddress, parcel: Parcel) -> list[Rate]:
        return self.carrier.rates(sender, to, parcel)

    def buy_label(self, order_id: int, rate_id: str) -> Shipment:
        if self.shipment(order_id):
            raise Conflict("This order already has a label. Void it first to buy another.")
        x = self.carrier.buy(rate_id)
        return self._save(
            order_id, carrier=x.carrier, service=x.service, tracking_number=x.tracking_number,
            tracking_url=x.tracking_url or tracking_url(x.carrier, x.tracking_number),
            provider_id=x.provider_id, cost_cents=x.cost_cents,
        )  # fmt: skip

    def enter_tracking(self, order_id: int, carrier: str, number: str) -> Shipment:
        if self.shipment(order_id):
            raise Conflict("This order already has a label. Void it first.")
        return self._save(
            order_id,
            carrier=carrier,
            tracking_number=number,
            tracking_url=tracking_url(carrier, number),
        )

    def _save(self, order_id: int, **fields) -> Shipment:
        row = Shipment(order_id=order_id, **fields)
        self.db.add(row)
        self.db.flush()
        return row

    def label_url(self, order_id: int) -> str:
        s = self.shipment(order_id)
        if s is None or not s.provider_id:
            raise NotFound("There's no label to print for this order.")
        return self.carrier.label_url(s.provider_id)

    def void(self, order_id: int) -> None:
        """Cancel an unused label. Carriers refund these within a few weeks."""
        s = self.shipment(order_id)
        if s is None:
            return
        if s.status != "label":
            raise Conflict("The package is already moving, so its label can't be voided.")
        if s.provider_id:
            self.carrier.void(s.provider_id)
        s.status = "voided"
        self.db.flush()

    def track(self, number: str, carrier_status: str) -> str:
        s = self.db.scalar(
            select(Shipment)
            .where(Shipment.tracking_number == number, Shipment.status != "voided")
            .order_by(Shipment.id.desc())
            .limit(1)
            .with_for_update()
        )
        new = PROGRESS.get(carrier_status)
        if s is None or new is None or s.status in (new, "delivered"):
            return "ignored"
        s.status = new
        assert _listener is not None, "app.container.wire() has not run"
        if new == "delivered":
            s.delivered_at = datetime.now(UTC)
            _listener(self.db).on_delivered(s.order_id)
        elif new == "problem":
            _listener(self.db).on_delivery_problem(s.order_id)
        return "ok"


__all__ = [
    "CannotShip", "Parcel", "Rate", "RateRules", "ShipAddress", "Shipping", "TrackingListener",
    "delivery_price", "labels_available", "set_listener",
]  # fmt: skip
