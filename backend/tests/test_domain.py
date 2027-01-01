"""Business rules on their own: no database, no web server."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.core.errors import Conflict
from app.modules.catalog.domain import Fit, key, parse_fits, read_query, write_fits
from app.modules.identity.domain import ROLES, Permission, can
from app.modules.inventory.domain import moving_average
from app.modules.orders.domain import (
    MOVES,
    STATUSES,
    PricedLine,
    TaxRule,
    check_move,
    refund_for,
    return_deadline,
    totals,
)  # fmt: skip
from app.modules.shipping.domain import CannotShip, RateRules, delivery_price, tracking_url

RATES = RateRules(995, 9900, 20, 2500, True, 1500)


@pytest.mark.parametrize(
    "goods,oz,state,expected",
    [
        (5000, 32, "TX", 995),
        (9900, 32, "TX", 0),  # free at exactly the limit
        (5000, 20 * 16, "TX", 995),  # exactly 20 lb isn't heavy
        (5000, 20 * 16 + 1, "TX", 995 + 2500),
        (20000, 400, "TX", 2500),  # heavy is charged even when the rest is free
        (5000, 32, "HI", 995 + 1500),
        (5000, 32, None, 995),
    ],
)
def test_delivery_price(goods, oz, state, expected):
    assert delivery_price(RATES, goods, oz, state) == expected


def test_no_remote_shipping():
    with pytest.raises(CannotShip):
        delivery_price(RateRules(995, None, 20, 0, False, 0), 1, 1, "AK")


def test_totals_and_tax():
    lines = [PricedLine(2, 5499), PricedLine(1, 18995, 5000)]
    t = totals(lines, 995, TaxRule(Decimal("8.25"), True, False))
    assert (t.goods, t.cores, t.tax) == (29993, 5000, 2887)  # 34993 * 8.25% = 2886.92
    assert t.total == 29993 + 5000 + 995 + 2887
    assert totals(lines, 995, TaxRule(Decimal("8.25"), True, True)).tax == 2969
    assert totals(lines, 995, TaxRule(Decimal("8.25"), False, True)).tax == 0
    assert totals(lines, 995, TaxRule(None, True, True)).tax is None


def test_refund_includes_its_share_of_tax():
    assert refund_for([PricedLine(1, 5000)], 20000, 1650) == 5000 + 413  # 412.5 rounds up
    assert refund_for([PricedLine(2, 5000, 5000)], 20000, 1650) == 21650


def test_order_moves():
    assert set(MOVES) == set(STATUSES)
    check_move("processing", "shipped")
    for current, new in [
        ("shipped", "cancelled"),
        ("delivered", "processing"),
        ("cancelled", "packed"),
    ]:
        with pytest.raises(Conflict):
            check_move(current, new)


def test_return_deadline():
    day = datetime(2027, 1, 1, tzinfo=UTC)
    assert return_deadline(day, 30) == datetime(2027, 1, 31, tzinfo=UTC)
    assert return_deadline(None, 30) is None


def test_moving_average():
    assert moving_average(0, 0, 10, 500) == 500
    assert moving_average(10, 500, 10, 700) == 600
    assert moving_average(3, 100, 0, 0) == 100


def test_part_number_key():
    assert key("45022-TBA A00") == key("45022tbaa00") and key("F-150") == "f150"


def test_fits_round_trip():
    text = "2015-2018 Honda Civic (2.0L); 2016 Land Rover Range Rover; 2020 BMW X5"
    fits = parse_fits(text)
    assert fits[0] == Fit(2015, 2018, "Honda", "Civic", "2.0L")
    assert (fits[1].make, fits[1].model) == ("Land Rover", "Range Rover")
    assert write_fits(fits) == text
    assert parse_fits("2016 chevy silverado 1500")[0].make == "Chevrolet"


@pytest.mark.parametrize(
    "bad", ["Honda Civic", "2018-2015 Honda Civic", "2015 Honda", "15 Honda Civic"]
)
def test_bad_fits(bad):
    with pytest.raises(ValueError):
        parse_fits(bad)


def test_search_words():
    q = read_query("2016 Civic brake-pads")
    assert (q.words, q.year) == (["civic", "brake", "pads"], 2016)
    assert read_query("2016").year is None  # could be a part number
    assert read_query("  ").words == []


def test_roles():
    assert ROLES["owner"] == frozenset(Permission)
    assert not can("shipping", Permission.COSTS_VIEW)
    assert not can("shipping", Permission.ORDERS_REFUND)
    assert not can("inventory", Permission.ORDERS_FULFILL)
    assert not can("manager", Permission.STAFF_MANAGE)
    assert not can("nobody", Permission.ORDERS_VIEW)


def test_tracking_links():
    assert "1Z9" in tracking_url("UPS", "1Z9")
    assert tracking_url("Local courier", "1") is None
