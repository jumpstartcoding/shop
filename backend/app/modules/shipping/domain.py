"""What delivery costs the customer. Pure rules, easy to change and test."""

from dataclasses import dataclass

from app.core.errors import AppError
from app.core.usa import REMOTE


class CannotShip(AppError):
    status_code = 422
    code = "cannot_ship"


@dataclass(frozen=True)
class RateRules:
    flat_cents: int
    free_over_cents: int | None
    heavy_over_lb: int
    heavy_cents: int
    remote: bool
    remote_cents: int


def delivery_price(rules: RateRules, goods_cents: int, weight_oz: int, state: str | None) -> int:
    """Flat rate, free over a total, plus surcharges for heavy orders and for AK and HI.
    Surcharges still apply when the flat rate is free: they cover real carrier costs."""
    if state in REMOTE and not rules.remote:
        raise CannotShip("Sorry, we don't ship to Alaska or Hawaii.")
    free = rules.free_over_cents is not None and goods_cents >= rules.free_over_cents
    price = 0 if free else rules.flat_cents
    if weight_oz > rules.heavy_over_lb * 16:
        price += rules.heavy_cents
    if state in REMOTE:
        price += rules.remote_cents
    return price


CARRIERS = {
    "USPS": "https://tools.usps.com/go/TrackConfirmAction?tLabels={}",
    "UPS": "https://www.ups.com/track?tracknum={}",
    "FedEx": "https://www.fedex.com/fedextrack/?trknbr={}",
    "DHL": "https://www.dhl.com/us-en/home/tracking.html?tracking-id={}",
}


def tracking_url(carrier: str, number: str) -> str | None:
    template = next((t for name, t in CARRIERS.items() if name.lower() in carrier.lower()), None)
    return template.format(number) if template else None


# Shippo's tracking words -> ours.
PROGRESS = {
    "TRANSIT": "in_transit",
    "DELIVERED": "delivered",
    "RETURNED": "problem",
    "FAILURE": "problem",
}
