import re

import pytest
from conftest import EMAIL_LINK, PASSWORD, browser
from sqlalchemy import text

from app.db import session_scope


def routes(app):
    for path, item in app.openapi()["paths"].items():
        for method in item:
            yield method.upper(), path


OPEN = (
    "/api/public/",
    "/api/webhooks/",
    "/api/health",
    "/api/auth/login",
    "/api/auth/set-password",
    "/api/auth/forgot",
)


def call(client, method, path):
    return client.request(
        method, re.sub(r"\{[^}]+\}", "1", path), json={} if method != "GET" else None
    )


def test_every_staff_route_needs_a_login(app, anon):
    checked = 0
    for method, path in routes(app):
        if not path.startswith(OPEN):
            assert call(anon, method, path).status_code == 401, f"{method} {path}"
            checked += 1
    assert checked > 60


def test_every_change_needs_the_csrf_token(app, owner):
    del owner.headers["X-CSRF-Token"]
    for method, path in routes(app):
        if method != "GET" and not path.startswith(OPEN):
            assert call(owner, method, path).status_code == 403, f"{method} {path}"


SHIPPING_MAY_NOT = [
    ("POST", "/api/parts"), ("PUT", "/api/parts/1"), ("POST", "/api/stock/receive"), ("GET", "/api/parts/export.csv"),
    ("POST", "/api/orders/1/refund"), ("POST", "/api/orders/1/cancel"), ("GET", "/api/reports/summary"),
    ("PATCH", "/api/settings"), ("GET", "/api/staff"), ("GET", "/api/vendors"), ("POST", "/api/returns/1/receive"),
]  # fmt: skip
INVENTORY_MAY_NOT = [
    ("POST", "/api/orders/1/ship"), ("POST", "/api/orders/1/refund"), ("GET", "/api/customers"),
    ("GET", "/api/reports/summary"), ("PATCH", "/api/settings"), ("GET", "/api/staff"),
]  # fmt: skip
MANAGER_MAY_NOT = [
    ("GET", "/api/staff"),
    ("POST", "/api/staff"),
    ("PATCH", "/api/settings"),
    ("GET", "/api/email-templates"),
]


@pytest.mark.parametrize(
    "role,refused",
    [
        ("shipping", SHIPPING_MAY_NOT),
        ("inventory", INVENTORY_MAY_NOT),
        ("manager", MANAGER_MAY_NOT),
    ],
)
def test_roles(sign_in, role, refused):
    c = sign_in(role)
    for method, path in refused:
        assert call(c, method, path).status_code == 403, f"{role} {method} {path}"


def test_shipping_never_sees_costs(sign_in, make_part):
    part = make_part()
    c = sign_in("shipping")
    assert c.get(f"/api/parts/{part['id']}").json()["average_cost_cents"] is None
    assert c.get("/api/parts").json()["items"][0]["average_cost_cents"] is None


def test_invite_and_set_password(owner, app, outbox):
    r = owner.post(
        "/api/staff", json={"name": "New Person", "email": "new@example.com", "role": "shipping"}
    )
    assert r.status_code == 201, r.text
    token = re.search(EMAIL_LINK, outbox("new@example.com")[0].get_body(("plain",)).get_content())[
        1
    ]
    with session_scope() as db:  # the one-time link doesn't stay in the database
        assert token not in str(db.execute(text("SELECT context FROM email_outbox")).all())
    with browser(app) as c:
        assert (
            c.post("/api/auth/set-password", json={"token": token, "password": "short"}).status_code
            == 422
        )
        good = {"token": token, "password": "a-long-password-1"}
        assert c.post("/api/auth/set-password", json=good).status_code == 204
        assert c.post("/api/auth/set-password", json=good).status_code == 410
        login = {"email": "new@example.com", "password": "a-long-password-1"}
        me = c.post("/api/auth/login", json=login).json()["user"]
        assert me["role"] == "shipping" and "orders.fulfill" in me["permissions"]


def test_forgot_password_tells_strangers_nothing(anon, outbox, app):
    [path] = [p for _, p in routes(app) if "forgot" in p]
    a = anon.post(path, json={"email": "owner@example.com"})
    b = anon.post(path, json={"email": "nobody@example.com"})
    assert (a.status_code, a.content) == (b.status_code, b.content)
    assert [m["To"] for m in outbox()] == ["owner@example.com"]


def test_turning_off_an_account_ends_its_sessions(owner, sign_in):
    c = sign_in("shipping")
    who = next(s for s in owner.get("/api/staff").json()["staff"] if s["role"] == "shipping")
    r = owner.patch(f"/api/staff/{who['id']}", json={"is_active": False})
    assert r.status_code == 200, r.text
    assert c.get("/api/orders").status_code == 401


def test_the_last_owner_stays(owner):
    me = next(s for s in owner.get("/api/staff").json()["staff"] if s["role"] == "owner")
    assert owner.patch(f"/api/staff/{me['id']}", json={"role": "shipping"}).status_code == 409
    assert owner.patch(f"/api/staff/{me['id']}", json={"is_active": False}).status_code == 409


def test_login_locks_after_many_failures(anon):
    bad = {"email": "owner@example.com", "password": "wrong-password"}
    codes = [anon.post("/api/auth/login", json=bad).status_code for _ in range(11)]
    assert codes[:10] == [401] * 10 and codes[10] == 429
    assert anon.post("/api/auth/login", json=bad | {"password": PASSWORD}).status_code == 429


def test_rate_limits(anon, make_part):
    body = {"name": "Al", "email": "a@example.com", "message": "Hi there"}
    codes = [anon.post("/api/public/contact", json=body).status_code for _ in range(6)]
    assert codes == [201] * 5 + [429]


def test_contact_goes_to_the_inbox(anon, owner):
    body = {"name": "Al", "email": "a@example.com", "message": "Got a hood for a 2016 Civic?"}
    anon.post("/api/public/contact", json=body)
    anon.post("/api/public/contact", json=body | {"website": "spam.example"})
    [msg] = owner.get("/api/inquiries").json()
    assert owner.post(f"/api/inquiries/{msg['id']}/handled").status_code == 204
    assert owner.get("/api/inquiries").json() == []


def test_origin_secret(app, monkeypatch):
    from app.config import get_settings
    from app.main import create_app

    monkeypatch.setenv("ORIGIN_SECRET", "edge")
    get_settings.cache_clear()
    try:
        with browser(create_app()) as c:
            assert c.get("/api/health").status_code == 403
            assert c.get("/api/health", headers={"x-origin-secret": "edge"}).status_code == 200
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


def test_secret_links_stay_out_of_logs():
    from app.main import _safe_path

    assert _safe_path("/api/public/orders/SECRET/cancel") == "/api/public/orders/***/cancel"
    assert _safe_path("/api/webhooks/shippo/SECRET") == "/api/webhooks/shippo/***"
    assert _safe_path("/api/orders/5") == "/api/orders/5"


def test_order_links_cannot_be_guessed(anon):
    assert anon.get("/api/public/orders/1").status_code == 422
    assert anon.get("/api/public/orders/" + "a" * 43).status_code == 404


def test_settings(owner, anon):
    r = owner.patch("/api/settings", json={"tax_state": None, "tax_rate": 5})
    assert r.status_code == 422
    r = owner.patch(
        "/api/settings",
        json={
            "name": "Ironside",
            "ship_free_over_cents": None,
            "hours": {"mon": {"open": "08:00", "close": "17:00"}},
        },
    )
    assert r.status_code == 200 and r.json()["ship_free_over_cents"] is None
    public = anon.get("/api/public/store").json()
    assert (
        public["name"] == "Ironside"
        and "tax_rate" not in public
        and "notify_by_email" not in public
    )
