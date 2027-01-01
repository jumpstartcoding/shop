import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from conftest import ADDRESS, browser, stripe_event
from sqlalchemy import text
from stripe.params.checkout import SessionCreateParams

from app.db import session_scope
from app.modules.payments.gateway import PaymentProviderError, StripeGateway


def stock(owner, part_id):
    p = owner.get(f"/api/parts/{part_id}").json()
    return p["on_hand"], p["reserved"], p["available"]


def test_quote(shopper, make_part):
    p = make_part(stock=3, price_cents=5000)
    q = shopper.quote([(p["id"], 2)]).json()
    assert (q["goods_cents"], q["shipping_cents"], q["tax_cents"]) == (10000, 0, 825)
    q = shopper.quote([(p["id"], 1)], state="OH").json()
    assert (q["shipping_cents"], q["tax_cents"], q["total_cents"]) == (995, 0, 5995)
    assert q["free_shipping_in_cents"] == 4900
    q = shopper.quote([(p["id"], 1)], method="pickup", state=None).json()
    assert (q["shipping_cents"], q["tax_cents"]) == (0, 413)
    q = shopper.quote([(p["id"], 9), (999, 1)]).json()
    assert [(x["problem"], x["quantity"]) for x in q["lines"]] == [("fewer", 3), ("gone", 0)]


def test_order_and_pay(shopper, make_part, gateway, owner, outbox, anon):
    p = make_part(stock=3, price_cents=5000, core_charge_cents=1000, name="Caliper")
    r = shopper.checkout([(p["id"], 2)])
    assert r.status_code == 201, r.text
    assert r.json()["pay_url"].startswith("https://checkout.stripe.test/")
    assert stock(owner, p["id"]) == (3, 2, 1)  # held while paying
    req = gateway.checkouts[0]
    assert req.amount_before_provider_tax == 10000 + 2000 + 990  # free shipping; 8.25% of 12000
    assert outbox() == []

    token = r.json()["order_url"].rsplit("/", 1)[1]
    page = anon.get(f"/api/public/orders/{token}").json()
    assert page["status"] == "awaiting_payment" and page["pay_url"] and page["number"] is None

    shopper.pay()
    page = anon.get(f"/api/public/orders/{token}").json()
    assert (
        page["status"] == "processing"
        and page["number"].endswith("-0001")
        and page["pay_url"] is None
    )
    assert page["events"][0]["message"] == "Order placed. $129.90 paid."
    assert stock(owner, p["id"]) == (3, 2, 1)

    receipt, notice = outbox("jo@example.com")[0], outbox("store@example.com")[0]
    body = receipt.get_body(("plain",)).get_content()
    assert "2 x Caliper ($100.00)" in body and "Core deposits: $20.00" in body and token in body
    assert "Dallas, TX 75201" in body
    assert "View your order" in receipt.get_body(("html",)).get_content()
    assert "New order" in notice["Subject"]
    customers = owner.get("/api/customers").json()["items"]
    assert [(c["email"], c["orders"], c["spent_cents"]) for c in customers] == [
        ("jo@example.com", 1, 12990)
    ]


def test_paying_is_recorded_once(shopper, make_part, anon, outbox):
    p = make_part()
    shopper.checkout([(p["id"], 1)])
    sid, oid, amount = shopper.session()
    obj = {"id": sid, "metadata": {"source": "shop-store"}, "payment_status": "paid",
           "payment_intent": "pi_1", "amount_total": amount, "total_details": {"amount_tax": 0}}  # fmt: skip
    send = lambda eid: stripe_event(anon, "checkout.session.completed", obj, eid).json()["outcome"]
    assert (send("evt_1"), send("evt_1"), send("evt_2")) == ("ok", "duplicate", "ok")
    assert len(outbox("jo@example.com")) == 1


def test_webhooks_need_a_real_signature(anon):
    r = stripe_event(anon, "checkout.session.completed", {"id": "x"}, secret="wrong")
    assert r.status_code == 400
    assert anon.post("/api/webhooks/stripe", content="{}").status_code == 400
    assert stripe_event(anon, "customer.created", {"id": "x"}).json()["outcome"] == "ignored"
    other = {"id": "cs_other", "metadata": {"source": "someone-else"}, "payment_status": "paid"}
    assert stripe_event(anon, "checkout.session.completed", other).json()["outcome"] == "ignored"


def test_double_click_makes_one_order(shopper, make_part, gateway):
    p, key = make_part(stock=2), str(uuid.uuid4())
    a = shopper.checkout([(p["id"], 1)], idempotency_key=key)
    b = shopper.checkout([(p["id"], 1)], idempotency_key=key)
    assert a.json() == b.json() and len(gateway.checkouts) == 1


def test_changed_price_is_refused(shopper, make_part, owner):
    p = make_part()
    r = shopper.checkout([(p["id"], 1)], expected_total_cents=1)
    assert r.status_code == 409 and r.json()["error"]["code"] == "cart_changed"
    assert stock(owner, p["id"]) == (5, 0, 5)


def test_sold_out_says_what_is_left(shopper, make_part):
    p = make_part(stock=2)
    shopper.checkout([(p["id"], 1)])
    r = shopper.client.post("/api/public/checkout", json={
        "items": [{"part_id": p["id"], "quantity": 2}], "method": "ship", "name": "Al Two",
        "email": "al@example.com", "phone": "555-123-4567", "address": ADDRESS,
        "expected_total_cents": 10000 + 825, "idempotency_key": str(uuid.uuid4()),
    })  # fmt: skip
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "out_of_stock"
    assert r.json()["error"]["details"] == [{"part_id": p["id"], "available": 1}]


def test_last_one_sells_once(app, make_part, owner, gateway):
    """Twelve people press Pay for the last one at the same moment."""
    from conftest import Shopper

    p = make_part(stock=1)

    def buy(_):
        with browser(app) as c:
            return (
                Shopper(c)
                .checkout([(p["id"], 1)], expected_total_cents=5000 + 995 + 413)
                .status_code
            )

    with ThreadPoolExecutor(12) as pool:
        codes = list(pool.map(buy, range(12)))
    assert sorted(codes) == [201] + [409] * 11
    assert stock(owner, p["id"]) == (1, 1, 0)


def test_crossed_carts_do_not_deadlock(app, make_part):
    from conftest import Shopper

    a, b = make_part(stock=50)["id"], make_part(stock=50)["id"]

    def buy(n):
        with browser(app) as c:
            return Shopper(c).checkout([(a, 1), (b, 1)] if n % 2 else [(b, 1), (a, 1)]).status_code

    with ThreadPoolExecutor(8) as pool:
        assert set(pool.map(buy, range(16))) == {201}


def test_stripe_down_keeps_nothing(shopper, make_part, gateway, owner):
    p = make_part()
    gateway.fail = PaymentProviderError("down")
    assert shopper.checkout([(p["id"], 1)]).status_code == 502
    assert stock(owner, p["id"]) == (5, 0, 5)
    with session_scope() as db:
        assert db.execute(text("SELECT count(*) FROM orders")).scalar() == 0


def test_giving_up_frees_the_stock(shopper, make_part, owner, anon):
    p = make_part()
    shopper.checkout([(p["id"], 2)])
    sid, oid, _ = shopper.session()
    stripe_event(
        anon, "checkout.session.expired", {"id": sid, "metadata": {"source": "shop-store"}}
    )
    assert stock(owner, p["id"]) == (5, 0, 5)
    assert owner.get("/api/orders?tab=all").json()["total"] == 0  # staff never see unpaid orders


def _age(hours):
    with session_scope() as db:
        db.execute(
            text("UPDATE orders SET created_at = created_at - make_interval(hours => :h)"),
            {"h": hours},
        )
        db.execute(
            text("UPDATE reservations SET expires_at = expires_at - make_interval(hours => :h)"),
            {"h": hours},
        )


def test_holds_end_by_themselves(shopper, make_part, owner):
    p = make_part(stock=1)
    shopper.checkout([(p["id"], 1)])
    _age(2)
    assert stock(owner, p["id"]) == (1, 0, 1)  # no job had to run
    from app.tasks import hourly

    assert hourly()["orders_expired"] == 1


def test_late_payment_for_a_sold_part_is_flagged(shopper, make_part, owner, outbox):
    p = make_part(stock=1)
    shopper.checkout([(p["id"], 1)])
    late, late_order, amount = shopper.session()
    _age(2)
    shopper.buy([(p["id"], 1)])
    obj = {"id": late, "metadata": {"source": "shop-store"}, "payment_status": "paid",
           "payment_intent": "pi_late", "amount_total": amount, "total_details": {"amount_tax": 0}}  # fmt: skip
    assert stripe_event(shopper.client, "checkout.session.completed", obj).json()["outcome"] == "ok"
    order = owner.get(f"/api/orders/{late_order}").json()
    assert order["status"] == "processing" and "isn't enough left" in order["attention"]
    assert owner.get("/api/orders?tab=attention").json()["total"] == 1
    assert (
        owner.post(f"/api/orders/{late_order}/cancel", json={}).json()["refunded_cents"] == amount
    )


def test_pickup_only_and_store_switches(shopper, make_part, owner):
    p = make_part(pickup_only=True)
    assert shopper.checkout([(p["id"], 1)]).status_code == 409
    assert shopper.checkout([(p["id"], 1)], method="pickup").status_code == 201
    owner.patch("/api/settings", json={"pickup_enabled": False})
    assert shopper.checkout([(p["id"], 1)], method="pickup").status_code == 409
    owner.patch("/api/settings", json={"online_payments_enabled": False})
    r = shopper.checkout([(make_part()["id"], 1)])
    assert "call us at 555-0100" in r.json()["error"]["message"]


def test_checkout_input_rules(shopper, make_part):
    p = make_part()["id"]
    bad = [{"address": None}, {"email": "nope"}, {"phone": ""}, {"items": []},
           {"address": ADDRESS | {"state": "ZZ"}}, {"address": ADDRESS | {"postal_code": "1"}},
           {"items": [{"part_id": p, "quantity": 1}] * 2}, {"items": [{"part_id": p, "quantity": -1}]}]  # fmt: skip
    for extra in bad:
        assert shopper.checkout([(p, 1)], **extra).status_code == 422, extra


def test_stripe_tax_sets_the_total(shopper, make_part, owner, gateway):
    owner.patch("/api/settings", json={"tax_mode": "stripe"})
    p = make_part(price_cents=10000)
    shopper.checkout([(p["id"], 1)])
    req = gateway.checkouts[0]
    assert req.tax_cents is None and req.tax_address.city == "Dallas"
    order = owner.get(f"/api/orders/{shopper.pay(tax=825)}").json()
    assert (order["tax_cents"], order["total_cents"], order["attention"]) == (825, 10825, None)


def test_what_stripe_is_sent(shopper, make_part, gateway):
    p = make_part(price_cents=5000, core_charge_cents=700)
    shopper.checkout([(p["id"], 2)], address=ADDRESS | {"state": "OH"})
    params = StripeGateway("sk_test_x", "usd").params(gateway.checkouts[0])
    lines = {x["price_data"]["product_data"]["name"]: (x["quantity"], x["price_data"]["unit_amount"])
             for x in params["line_items"]}  # fmt: skip
    assert lines == {"Brake pads": (2, 5000), "Refundable core deposit: Brake pads": (2, 700)}
    # Stripe refuses a page that closes in under 30 minutes.
    left = datetime.fromtimestamp(params["expires_at"], UTC) - datetime.now(UTC)
    assert timedelta(minutes=30) < left < timedelta(hours=24)
    assert params["metadata"]["order_id"] and params["success_url"].endswith("?paid=1")
    # Each Stripe library is tied to one API version, which refuses fields it dropped.
    known = SessionCreateParams.__annotations__
    assert set(params) <= set(known), set(params) - set(known)
    assert params["allowed_payment_method_types"] == ["card"]


def test_find_my_orders(shopper, make_part, anon, outbox):
    _, token = shopper.buy([(make_part()["id"], 1)])
    before = len(outbox())
    yes = anon.post("/api/public/orders/find", json={"email": "JO@example.com"})
    no = anon.post("/api/public/orders/find", json={"email": "nobody@example.com"})
    assert yes.json() == no.json() and len(outbox()) == before + 1
    assert token in outbox()[-1].get_body(("plain",)).get_content()


def test_cart_reminder_and_unsubscribe(shopper, make_part, owner, outbox, anon):
    from app.tasks import hourly

    owner.patch("/api/settings", json={"cart_reminders": True})
    p = make_part(stock=20)["id"]
    shopper.checkout([(p, 1)], wants_reminder=True)
    shopper.checkout([(p, 1)], wants_reminder=False, email="quiet@example.com")
    _age(5)
    assert hourly()["reminders"] == 1 and hourly()["reminders"] == 0
    [mail] = outbox("jo@example.com")
    url = mail["List-Unsubscribe"].strip("<>").replace("https://shop.example", "")
    assert "button" in anon.get(url).text  # opening the link changes nothing
    assert anon.post(url).status_code == 200
    shopper.checkout([(p, 1)], wants_reminder=True)
    _age(5)
    assert hourly()["reminders"] == 0
    assert outbox("quiet@example.com") == []


def test_no_reminder_after_ordering(shopper, make_part, owner, outbox):
    from app.tasks import hourly

    owner.patch("/api/settings", json={"cart_reminders": True})
    p = make_part()["id"]
    shopper.checkout([(p, 1)], wants_reminder=True)
    _age(5)
    shopper.buy([(p, 1)])
    assert hourly()["reminders"] == 0
