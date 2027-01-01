"""Integer-cent money helpers. Rounding is half-up everywhere."""

from decimal import ROUND_HALF_UP, Decimal


def round_cents(value: Decimal) -> int:
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def percent_of(cents: int, pct: Decimal) -> int:
    return round_cents(Decimal(cents) * Decimal(pct) / 100)


def dollars(cents: int | None) -> str:
    cents = cents or 0
    return f"{'-' if cents < 0 else ''}${abs(cents) / 100:,.2f}"
