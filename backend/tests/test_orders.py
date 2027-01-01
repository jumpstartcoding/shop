import pytest
from conftest import stripe_event
from sqlalchemy import text

from app.db import session_scope
from app.modules.payments.gateway import PaymentProviderError


@pytest.fixture
def order(shopper, make_part):
    """A paid order for 2 of a $50 part with 5 in stock. (order id, link token, part id)"""
    part = make_part(stock=5, cost=2000)["id"]
    return *shopper.buy([(part, 2)]), part


def ok(r, code=200):
    assert r.status_code == code, r.text
    return r.json() if r.content else None


def level(c, part_id):
    return c.get(f"/api/parts/{part_id}").json()["on_hand"]


def test_pack_label_ship_deliver(order, sign_in, owner, anon, outbox, carrier):
    oid, token, part = order
    packer = sign_in("shipping")
    ok(packer.post(f"/api/orders/{oid}/pack"))
    box = {"weight_oz": 70, "length_in": 12, "width_in": 9, "height_in": 4}
    [rate] = ok(packer.post(f"/api/orders/{oid}/rates", json=box))
    ok(packer.post(f"/api/orders/{oid}/label", json={"rate_id": rate["id"]}))
    assert packer.post(f"/api/orders/{oid}/label", json={"rate_id": rate["id"]}).status_code == 409
    assert carrier.bought == ["rate_1"]  # never two labels for one order
    assert ok(packer.get(f"/api/orders/{oid}/label"))["url"].endswith("txn_1.pdf")
    assert anon.get(f"/api/public/orders/{token}").json()["tracking"] is None  # not until it ships

    out = ok(packer.post(f"/api/orders/{oid}/ship", json={}))
    assert out["status"] == "shipped" and "unit_cost_cents" not in out["items"][0]
    assert ok(owner.get(f"/api/orders/{oid}"))["items"][0]["unit_cost_cents"] == 2000
    assert level(owner, part) == 3
    assert "94001" in outbox("jo@example.com")[-1].get_body(("plain",)).get_content()
    assert anon.get(f"/api/public/orders/{token}").json()["tracking"]["number"] == "94001"

    hook = lambda status, key="ship-hook-secret": anon.post(
        f"/api/webhooks/shippo/{key}",
        json={
            "event": "track_updated",
            "data": {"tracking_number": "94001", "tracking_status": {"status": status}},
        },
    )
    assert hook("DELIVERED", "guess").status_code == 404
    assert hook("TRANSIT").json()["outcome"] == "ok"
    assert hook("DELIVERED").json()["outcome"] == "ok"
    assert hook("DELIVERED").json()["outcome"] == "ignored"
    assert anon.get(f"/api/public/orders/{token}").json()["status"] == "delivered"


def test_ship_by_hand(order, owner):
    oid, *_ = order
    assert owner.post(f"/api/orders/{oid}/ship", json={}).status_code == 422
    assert owner.post(f"/api/orders/{oid}/ship", json={"carrier": "UPS"}).status_code == 422
    out = ok(
        owner.post(f"/api/orders/{oid}/ship", json={"carrier": "UPS", "tracking_number": "1Z9"})
    )
    assert "ups.com" in out["shipment"]["tracking_url"]
    assert ok(owner.post(f"/api/orders/{oid}/delivered"))["status"] == "delivered"


def test_pickup(shopper, make_part, owner, outbox):
    part = make_part(stock=1)["id"]
    oid, _ = shopper.buy([(part, 1)], method="pickup")
    assert (
        owner.post(
            f"/api/orders/{oid}/ship", json={"carrier": "UPS", "tracking_number": "1"}
        ).status_code
        == 409
    )
    ok(owner.post(f"/api/orders/{oid}/ready"))
    assert "1 Main St" in outbox("jo@example.com")[-1].get_body(("plain",)).get_content()
    assert ok(owner.post(f"/api/orders/{oid}/picked-up"))["status"] == "delivered"
    assert level(owner, part) == 0


def test_wrong_count_blocks_shipping(order, owner):
    oid, _, part = order
    ok(owner.post(f"/api/stock/{part}/count", json={"counted": 1, "note": "Recount"}))
    r = owner.post(f"/api/orders/{oid}/ship", json={"carrier": "UPS", "tracking_number": "1"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "count_too_low"
    assert ok(owner.get(f"/api/orders/{oid}"))["status"] == "processing"  # nothing half done


def test_customer_cancels(order, anon, owner, gateway, outbox):
    oid, token, part = order
    page = ok(anon.post(f"/api/public/orders/{token}/cancel"))
    assert page["status"] == "cancelled" and page["refunded_cents"] == page["paid_cents"]
    assert gateway.refunded == page["paid_cents"]
    p = owner.get(f"/api/parts/{part}").json()
    assert (p["on_hand"], p["available"]) == (5, 5)
    mail = outbox("jo@example.com")
    assert len(mail) == 2 and "refunded" in mail[-1].get_body(("plain",)).get_content()
    assert anon.post(f"/api/public/orders/{token}/cancel").status_code == 409


def test_customer_cannot_cancel_once_packed(order, anon, owner):
    oid, token, _ = order
    ok(owner.post(f"/api/orders/{oid}/pack"))
    assert anon.post(f"/api/public/orders/{token}/cancel").json()["error"]["code"] == "too_late"
    assert (
        ok(owner.post(f"/api/orders/{oid}/cancel", json={"reason": "Broken"}))["status"]
        == "cancelled"
    )


def test_failed_refund_undoes_the_cancel(order, anon, gateway, owner):
    oid, token, part = order
    gateway.fail = PaymentProviderError("no")
    assert anon.post(f"/api/public/orders/{token}/cancel").status_code == 502
    assert ok(owner.get(f"/api/orders/{oid}"))["status"] == "processing"
    assert owner.get(f"/api/parts/{part}").json()["available"] == 3


def test_refunds(order, owner, gateway, outbox):
    oid, *_ = order
    url, paid = f"/api/orders/{oid}/refund", ok(owner.get(f"/api/orders/{oid}"))["paid_cents"]
    body = {"amount_cents": 1000, "reason": "Late", "refunded_so_far_cents": 0}
    assert ok(owner.post(url, json=body))["refunded_cents"] == 1000
    assert owner.post(url, json=body).status_code == 409  # double click
    too_much = {"amount_cents": paid, "reason": "All", "refunded_so_far_cents": 1000}
    assert owner.post(url, json=too_much).json()["error"]["code"] == "refund_too_large"
    assert gateway.refunded == 1000
    assert "$10.00" in outbox("jo@example.com")[-1].get_body(("plain",)).get_content()


def test_refund_made_in_stripe(order, owner, anon):
    oid, *_ = order
    intent = ok(owner.get(f"/api/orders/{oid}"))["payment"]["provider_id"]
    ok(
        owner.post(
            f"/api/orders/{oid}/refund",
            json={"amount_cents": 500, "reason": "x", "refunded_so_far_cents": 0},
        )
    )
    # Stripe also reports our own refund; only the part we didn't make is new.
    for total in (500, 1700):
        stripe_event(anon, "charge.refunded", {"payment_intent": intent, "amount_refunded": total})
    assert ok(owner.get(f"/api/orders/{oid}"))["refunded_cents"] == 1700


def test_dispute_raises_a_flag(order, owner, anon, outbox):
    oid, *_ = order
    intent = ok(owner.get(f"/api/orders/{oid}"))["payment"]["provider_id"]
    stripe_event(anon, "charge.dispute.created", {"payment_intent": intent, "amount": 5000})
    assert "disputed $50.00" in ok(owner.get(f"/api/orders/{oid}"))["attention"]
    assert "attention" in outbox("store@example.com")[-1]["Subject"]
    assert ok(owner.post(f"/api/orders/{oid}/attention/clear"))["attention"] is None


@pytest.fixture
def delivered(order, owner):
    oid, token, part = order
    ok(owner.post(f"/api/orders/{oid}/ship", json={"carrier": "UPS", "tracking_number": "1Z"}))
    ok(owner.post(f"/api/orders/{oid}/delivered"))
    return order


def ask(anon, token, quantity=1, item=None):
    page = anon.get(f"/api/public/orders/{token}").json()
    items = [{"item_id": item or page["items"][0]["id"], "quantity": quantity}]
    return anon.post(
        f"/api/public/orders/{token}/returns", json={"items": items, "reason": "Doesn't fit"}
    )


@pytest.mark.parametrize("good,stock", [(True, 4), (False, 3)])
def test_return(delivered, anon, owner, gateway, outbox, good, stock):
    oid, token, part = delivered
    ok(ask(anon, token), 201)
    assert ask(anon, token, 2).status_code == 422  # only one left to return
    assert ask(anon, token, 1, item=999).status_code == 422
    [ret] = ok(owner.get("/api/returns"))
    # $50.00 plus half of the order's $8.25 tax
    assert ret["suggested_refund_cents"] == 5413
    assert owner.post(f"/api/returns/{ret['id']}/approve", json={}).status_code == 204
    assert ret["number"] in outbox("jo@example.com")[-1].get_body(("plain",)).get_content()
    done = {"resellable_item_ids": [ret["items"][0]["id"]] if good else [], "refund_cents": 5413}
    assert owner.post(f"/api/returns/{ret['id']}/receive", json=done).status_code == 204
    assert owner.post(f"/api/returns/{ret['id']}/receive", json=done).status_code == 409
    assert gateway.refunded == 5413 and level(owner, part) == stock
    kinds = [m["kind"] for m in owner.get(f"/api/stock/{part}/movements").json()]
    assert kinds[0] == ("return" if good else "writeoff") and "return" in kinds


def test_declined_return_can_be_asked_again(delivered, anon, owner):
    _, token, _ = delivered
    ok(ask(anon, token, 2), 201)
    rid = ok(owner.get("/api/returns"))[0]["id"]
    assert owner.post(f"/api/returns/{rid}/decline", json={}).status_code == 422  # say why
    assert (
        owner.post(f"/api/returns/{rid}/decline", json={"message": "Installed"}).status_code == 204
    )
    ok(ask(anon, token, 2), 201)


def test_return_window(delivered, anon, owner):
    oid, token, _ = delivered
    with session_scope() as db:
        db.execute(text("UPDATE orders SET delivered_at = now() - interval '31 days'"))
    assert anon.get(f"/api/public/orders/{token}").json()["returnable"] == {}
    assert ask(anon, token).json()["error"]["code"] == "too_late"
    item = ok(owner.get(f"/api/orders/{oid}"))["items"][0]["id"]
    staff = {"items": [{"item_id": item, "quantity": 1}], "reason": "Goodwill"}
    ok(owner.post(f"/api/orders/{oid}/returns", json=staff), 201)  # staff may make exceptions


def test_address_fix(order, owner):
    oid, *_ = order
    new = {"line1": "6 Oak Ave", "city": "Dallas", "state": "TX", "postal_code": "75201"}
    assert ok(owner.put(f"/api/orders/{oid}/address", json=new))["ship_line1"] == "6 Oak Ave"
    assert owner.put(f"/api/orders/{oid}/address", json=new | {"state": "OH"}).status_code == 409


def test_voided_label_allows_another(order, owner, carrier):
    oid, *_ = order
    ok(owner.post(f"/api/orders/{oid}/label", json={"rate_id": "r"}))
    assert ok(owner.delete(f"/api/orders/{oid}/label"))["shipment"] is None
    ok(owner.post(f"/api/orders/{oid}/label", json={"rate_id": "r"}))
    assert carrier.voided == ["txn_1"]


def test_lists_and_search(order, owner):
    row = ok(owner.get("/api/orders"))["items"][0]
    assert row["units"] == 2 and row["number"]
    for q in ("jo buyer", "jo@example", row["number"], "P00001"):
        assert ok(owner.get("/api/orders", params={"q": q, "tab": "all"}))["total"] == 1, q
    assert ok(owner.get("/api/orders", params={"q": "zzz", "tab": "all"}))["total"] == 0


def test_documents(order, owner, anon):
    oid, token, _ = order
    for c, url in [
        (anon, f"/api/public/orders/{token}/receipt.pdf"),
        (owner, f"/api/orders/{oid}/packing-slip.pdf"),
    ]:
        r = c.get(url)
        assert r.status_code == 200 and r.content.startswith(b"%PDF")


def test_reports(delivered, owner, anon, sign_in):
    oid, token, part = delivered
    ok(
        owner.post(
            "/api/expenses",
            json={
                "spent_on": str(owner.get("/api/dashboard").json()["today"]),
                "category": "Boxes",
                "amount_cents": 700,
            },
        ),
        201,
    )
    s = ok(owner.get("/api/reports/summary"))["summary"]
    assert (s["orders"], s["goods_cents"], s["cost_cents"], s["expenses_cents"]) == (
        1,
        10000,
        4000,
        700,
    )
    assert s["profit_cents"] == 10000 - 4000 - 700  # free shipping over $99; tax isn't income
    dash = ok(owner.get("/api/dashboard"))
    assert dash["sales_today"]["orders"] == 1 and len(dash["by_day"]) == 30
    assert dash["stock"] == {"units": 3, "value_cents": 6000, "parts": 1}
    assert "sales_today" not in ok(sign_in("shipping").get("/api/dashboard"))
    csv = owner.get("/api/reports/sales.csv").text.splitlines()
    assert len(csv) == 2 and ",100.00," in csv[1]


def test_unshipped_orders_count_todays_cost(shopper, make_part, owner):
    shopper.buy([(make_part(stock=5, cost=2000)["id"], 2)])
    report = owner.get("/api/reports/summary").json()
    assert report["summary"]["cost_cents"] == 4000
    assert report["summary"]["orders_without_cost"] == 1
    assert report["top_parts"][0]["cost_cents"] == 4000
