"""Order rules with no database in them: totals, status changes, returns."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from app.core.errors import Conflict
from app.core.money import percent_of, round_cents

STATUSES = (
    "awaiting_payment", "processing", "packed", "ready", "shipped", "delivered", "cancelled", "expired",
)  # fmt: skip
METHODS = ("ship", "pickup")
OPEN = ("processing", "packed", "ready")  # paid, still in the building
DONE = ("shipped", "delivered")
PAID = OPEN + DONE + ("cancelled",)

# status -> statuses it may move to. Anything else is refused.
MOVES: dict[str, tuple[str, ...]] = {
    "awaiting_payment": ("processing", "expired"),
    "expired": ("processing",),  # the payment arrived late
    "processing": ("packed", "ready", "shipped", "cancelled"),
    "packed": ("ready", "shipped", "cancelled"),
    "ready": ("delivered", "cancelled"),
    "shipped": ("delivered",),
    "delivered": (),
    "cancelled": (),
}
LABELS = {
    "awaiting_payment": "waiting for payment", "processing": "being prepared", "packed": "packed",
    "ready": "ready for pickup", "shipped": "shipped", "delivered": "delivered",
    "cancelled": "cancelled", "expired": "unpaid and expired",
}  # fmt: skip


def check_move(current: str, new: str) -> None:
    if new not in MOVES[current]:
        raise Conflict(
            f"This order is {LABELS[current]}, so it can't be marked {LABELS[new]}.",
            code="wrong_status",
        )


@dataclass(frozen=True)
class PricedLine:
    quantity: int
    unit_cents: int
    core_cents: int = 0


@dataclass(frozen=True)
class TaxRule:
    """rate None means the payment provider works tax out on the payment page."""

    rate: Decimal | None
    applies: bool
    on_shipping: bool


@dataclass(frozen=True)
class Totals:
    goods: int
    cores: int
    shipping: int
    tax: int | None

    @property
    def total(self) -> int:
        return self.goods + self.cores + self.shipping + (self.tax or 0)


def totals(lines: list[PricedLine], shipping: int, tax: TaxRule) -> Totals:
    goods = sum(x.quantity * x.unit_cents for x in lines)
    cores = sum(x.quantity * x.core_cents for x in lines)
    if tax.rate is None:
        return Totals(goods, cores, shipping, None)
    base = goods + cores + (shipping if tax.on_shipping else 0)
    return Totals(goods, cores, shipping, percent_of(base, tax.rate) if tax.applies else 0)


def refund_for(lines: list[PricedLine], order_goods_and_cores: int, order_tax: int) -> int:
    """What returned items cost the customer, with their share of the tax."""
    amount = sum(x.quantity * (x.unit_cents + x.core_cents) for x in lines)
    if not order_goods_and_cores:
        return amount
    return amount + round_cents(Decimal(order_tax) * amount / order_goods_and_cores)


def return_deadline(handed_over: datetime | None, window_days: int) -> datetime | None:
    return handed_over + timedelta(days=window_days) if handed_over else None
