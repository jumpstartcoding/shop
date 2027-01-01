"""Demo mode: a store that can be shown before it opens, and emptied afterwards."""

import pytest
from sqlalchemy import func, select

from app import tasks
from app.config import get_settings
from app.core.email import OutgoingEmail, send_email
from app.db import session_scope
from app.modules.catalog.models import Part
from app.modules.inventory.models import StockLevel
from app.modules.orders.models import Customer, Order
from app.modules.payments import gateway as gw
from app.modules.store.public import get_store


@pytest.fixture
def production(monkeypatch):
    """Settings like the live site before Stripe is connected."""
    s = get_settings()
    monkeypatch.setattr(s, "environment", "production")
    monkeypatch.setattr(s, "stripe_secret_key", type(s.stripe_secret_key)(""))
    gw.set_gateway(None)  # the real choice of provider, not the test fake
    return s


@pytest.fixture
def demo(production, monkeypatch):
    monkeypatch.setattr(production, "demo_mode", True)
    return production


def count(model):
    with session_scope() as db:
        return db.scalar(select(func.count()).select_from(model))


def test_production_has_no_practice_services_by_default(production):
    assert not gw.available() and not gw.demo_mode()
    assert not tasks.run({"task": "load_demo"})["ok"]
    assert not tasks.run({"task": "clear_demo"})["ok"]


def test_live_keys_switch_demo_mode_off(demo, monkeypatch):
    assert demo.demo
    monkeypatch.setattr(demo, "stripe_secret_key", type(demo.stripe_secret_key)("sk_live_x"))
    assert not demo.demo and not gw.demo_mode()
    assert not tasks.run({"task": "clear_demo"})["ok"]


def test_demo_emails_are_never_sent(demo, outbox):
    assert send_email(OutgoingEmail(to="a@example.com", subject="Hi", text="Hi", html="")) is None
    assert outbox() == []


def test_load_then_clear(demo, make_part, owner):
    mine = make_part(stock=5, name="My own part", part_number="MINE-1")
    with session_scope() as db:
        before = get_store(db).address_line1
    done = tasks.run({"task": "load_demo"})
    assert done == {"ok": True, "parts_added": 20}
    assert not tasks.run({"task": "load_demo"})["ok"]  # once is enough
    assert count(Part) == 21 and count(Order) == 16

    orders = owner.get("/api/orders").json()
    rows = orders["items"] if isinstance(orders, dict) else orders
    emails = owner.get(
        "/api/emails", params={"entity_type": "order", "entity_id": rows[0]["id"]}
    ).json()
    assert emails[0]["status"] == "sent"
    email = owner.get(f"/api/emails/{emails[0]['id']}").json()
    assert "{" not in email["text"] and email["subject"]

    cleared = tasks.run({"task": "clear_demo"})
    assert cleared == {"ok": True, "parts_removed": 20, "orders_removed": 16}
    with session_scope() as db:
        assert [p.name for p in db.scalars(select(Part))] == ["My own part"]
        assert db.get(StockLevel, mine["id"]).on_hand == 5
        assert get_store(db).address_line1 == before and get_store(db).tagline is None
    assert count(Customer) == 0


def test_clearing_gives_back_stock_from_practice_orders(demo, make_part, shopper, owner):
    part = make_part(stock=5)
    order = shopper.checkout([(part["id"], 2)])
    with session_scope() as db:
        o = db.scalar(select(Order))
        session = db.scalar(select(gw_payment().session_id))
        oid = o.id
    assert order.status_code < 300
    assert (
        shopper.client.post(f"/api/public/demo-pay/{session}", json={"paid": True}).status_code
        == 204
    )
    shipped = owner.post(
        f"/api/orders/{oid}/ship", json={"carrier": "UPS", "tracking_number": "1Z1"}
    )
    assert shipped.status_code < 300
    with session_scope() as db:
        assert db.get(StockLevel, part["id"]).on_hand == 3
    assert tasks.run({"task": "clear_demo"})["ok"]
    with session_scope() as db:
        assert db.get(StockLevel, part["id"]).on_hand == 5


def gw_payment():
    from app.modules.payments.models import Payment

    return Payment


def test_practice_payments_never_reach_stripe(gateway):
    assert isinstance(gw.gateway_for("demo_pi_1"), gw.DemoGateway)
    assert gw.gateway_for("pi_real") is gateway
