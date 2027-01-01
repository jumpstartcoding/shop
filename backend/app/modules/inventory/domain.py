"""Stock rules with no database in them."""

from decimal import Decimal

from app.core.errors import AppError, Conflict
from app.core.money import round_cents


class OutOfStock(Conflict):
    code = "out_of_stock"

    def __init__(self, short: dict[int, int]):
        """short: part id -> how many can still be had."""
        super().__init__(
            "Some items in your cart just sold out or have fewer left.",
            details=[{"part_id": p, "available": n} for p, n in short.items()],
        )
        self.short = short


class CountTooLow(AppError):
    status_code = 409
    code = "count_too_low"


def moving_average(on_hand: int, average: int, added: int, unit_cost: int) -> int:
    """New average unit cost after receiving `added` units at `unit_cost`."""
    total = on_hand + added
    if total <= 0:
        return average
    return round_cents(Decimal(on_hand * average + added * unit_cost) / total)


def available(on_hand: int, reserved: int) -> int:
    return max(on_hand - reserved, 0)
