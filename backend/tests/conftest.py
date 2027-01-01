"""Tests run against a real Postgres database (TEST_DATABASE_URL), migrated with Alembic,
so constraints, locking, and search behave exactly as in production."""

import hashlib
import hmac
import io
import json
import os
import shutil
import tempfile
import time
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

TEST_DB = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://postgres@127.0.0.1:5433/shop_test"
)
FILES_DIR = tempfile.mkdtemp(prefix="shop-test-files-")
WEBHOOK_SECRET = "whsec_test_secret"
os.environ.update(
    DATABASE_URL=TEST_DB,
    ENVIRONMENT="test",
    ORIGIN_SECRET="",
    FILES_DIR=FILES_DIR,
    STORAGE_BACKEND="local",
    EMAIL_BACKEND="file",
    JOB_QUEUE_URL="",
    PUBLIC_BASE_URL="https://shop.example",
    # Payments are "configured" in tests, but every Stripe call goes to FakeGateway below.
    STRIPE_SECRET_KEY="sk_test_not_a_real_key",
    STRIPE_WEBHOOK_SECRET=WEBHOOK_SECRET,
    SHIPPO_API_TOKEN="",
    SHIPPO_WEBHOOK_TOKEN="ship-hook-secret",
)

from app.config import get_settings  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db import reset_engine, session_scope  # noqa: E402
from app.modules.payments import gateway as payment_gateway  # noqa: E402
from app.modules.shipping import gateway as carrier_gateway  # noqa: E402

PASSWORD = "correct-horse-battery"
EMAIL_LINK = r"#(?:token=)?([\w-]{20,})"
PASSWORD_HASH = hash_password(PASSWORD)


@pytest.fixture(scope="session", autouse=True)
def database():
    get_settings.cache_clear()
    engine = create_engine(TEST_DB)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    engine.dispose()
    from app.tasks import migrate

    migrate()
    reset_engine()
    yield


@pytest.fixture(autouse=True)
def clean(database):
    from app.models import Base

    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with session_scope() as db:
        db.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
        for role in ("owner", "manager", "inventory", "shipping"):
            db.execute(
                text(
                    "INSERT INTO users (email, name, password_hash, role, is_active, failed_login_count) "
                    "VALUES (:e, :n, :h, :r, true, 0)"
                ),
                {"e": f"{role}@example.com", "n": role.title(), "h": PASSWORD_HASH, "r": role},
            )
        db.execute(
            text(
                "INSERT INTO store (id, name, email, phone, hours, address_line1, city, state, "
                "postal_code, timezone, return_window_days, tax_mode, tax_rate, tax_state, "
                "tax_shipping, ship_flat_cents, ship_free_over_cents, ship_heavy_over_lb, "
                "ship_heavy_cents, ship_remote_cents, ship_remote, pickup_enabled, "
                "online_payments_enabled, notify_by_email, cart_reminders) VALUES (1, 'Test Parts', "
                "'store@example.com', '555-0100', '{}', '1 Main St', 'Austin', 'TX', '78701', "
                "'America/Chicago', 30, 'manual', 8.25, 'TX', false, 995, 9900, 20, 2500, 1500, "
                "true, true, true, true, false)"
            )
        )


class FakeGateway:
    """Stands in for Stripe: remembers what it was asked and can be told to fail."""

    def __init__(self):
        self.checkouts, self.refunds, self.fail = [], {}, None

    def create_checkout(self, req):
        if self.fail:
            raise self.fail
        self.checkouts.append(req)
        sid = f"cs_test_{len(self.checkouts)}"
        return payment_gateway.CheckoutSession(sid, f"https://checkout.stripe.test/{sid}")

    def refund(self, *, payment_intent, amount_cents, idempotency_key, note):
        if self.fail:
            raise self.fail
        self.refunds.setdefault(idempotency_key, amount_cents)
        return f"re_{idempotency_key}"

    @property
    def refunded(self):
        return sum(self.refunds.values())


class FakeCarrier:
    def __init__(self):
        self.bought, self.voided = [], []

    def rates(self, sender, to, parcel):
        return [carrier_gateway.Rate("rate_1", "USPS", "Ground Advantage", 870, 4)]

    def buy(self, rate_id):
        self.bought.append(rate_id)
        return carrier_gateway.Label("txn_1", "USPS", "Ground Advantage", "94001", None, 870)

    def label_url(self, provider_id):
        return f"https://labels.example/{provider_id}.pdf"

    def void(self, provider_id):
        self.voided.append(provider_id)


@pytest.fixture(autouse=True)
def gateway():
    fake = FakeGateway()
    payment_gateway.set_gateway(fake)
    yield fake
    payment_gateway.set_gateway(None)


@pytest.fixture(autouse=True)
def carrier():
    fake = FakeCarrier()
    carrier_gateway.set_carrier(fake)
    yield fake
    carrier_gateway.set_carrier(None)


@pytest.fixture(autouse=True)
def outbox():
    """Emails 'sent' during the test, as parsed messages, oldest first."""
    import email
    from email import policy

    box = Path(FILES_DIR) / "outbox"
    shutil.rmtree(box, ignore_errors=True)

    def read(to=None):
        files = (
            sorted(box.glob("*.eml"), key=lambda p: p.stat().st_mtime_ns) if box.exists() else []
        )
        mail = [email.message_from_bytes(p.read_bytes(), policy=policy.default) for p in files]
        return [m for m in mail if to is None or m["To"] == to]

    return read


@pytest.fixture(scope="session")
def app():
    from app.main import create_app

    return create_app()


def browser(app):
    # https base URL so the Secure session cookie is sent back, as in production.
    return TestClient(app, base_url="https://testserver")


@pytest.fixture
def anon(app):
    with browser(app) as c:
        yield c


@pytest.fixture
def sign_in(app):
    """sign_in("shipping") -> a browser signed in with that role."""

    def go(role="owner", password=PASSWORD):
        c = browser(app)
        r = c.post("/api/auth/login", json={"email": f"{role}@example.com", "password": password})
        assert r.status_code == 200, r.text
        c.headers["X-CSRF-Token"] = r.json()["csrf_token"]
        return c

    return go


@pytest.fixture
def owner(sign_in):
    return sign_in("owner")


def jpeg(size=(800, 600)):
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", size, (90, 120, 140)).save(out, "JPEG")
    return out.getvalue()


@pytest.fixture
def make_part(owner):
    """make_part(stock=3, price_cents=5000, ...) -> the part as staff see it."""

    def go(stock=5, cost=2000, **fields):
        data = {
            "name": "Brake pads",
            "status": "active",
            "price_cents": 5000,
            "weight_oz": 32,
            "fitments": [{"year_from": 2015, "year_to": 2018, "make": "Honda", "model": "Civic"}],
        } | fields
        r = owner.post("/api/parts", json=data)
        assert r.status_code == 201, r.text
        part = r.json()
        if stock:
            line = {"part_id": part["id"], "quantity": stock, "unit_cost_cents": cost}
            assert owner.post("/api/stock/receive", json={"lines": [line]}).status_code == 204
        return part

    return go


ADDRESS = {"line1": "5 Oak Ave", "city": "Dallas", "state": "TX", "postal_code": "75201"}


class Shopper:
    """Drives the public checkout the way the website does."""

    def __init__(self, client):
        self.client = client

    def quote(self, items, method="ship", state="TX"):
        lines = [{"part_id": p, "quantity": n} for p, n in items]
        return self.client.post(
            "/api/public/cart/quote", json={"items": lines, "method": method, "state": state}
        )

    def checkout(self, cart, method="ship", address=ADDRESS, **extra):
        state = (address or ADDRESS).get("state")
        total = self.quote(
            cart, method, state if len(state) == 2 and state != "ZZ" else "TX"
        ).json()["total_cents"]
        body = {
            "items": [{"part_id": p, "quantity": n} for p, n in cart],
            "method": method,
            "name": "Jo Buyer",
            "email": "jo@example.com",
            "phone": "555-123-4567",
            "address": address if method == "ship" else None,
            "expected_total_cents": total,
            "idempotency_key": str(uuid.uuid4()),
        } | extra
        return self.client.post("/api/public/checkout", json=body)

    def session(self):
        from app.modules.payments.models import Payment

        with session_scope() as db:
            p = db.query(Payment).order_by(Payment.id.desc()).first()
            return p.session_id, p.order_id, p.amount_cents

    def pay(self, tax=None):
        session_id, order_id, amount = self.session()
        r = stripe_event(
            self.client,
            "checkout.session.completed",
            {
                "id": session_id,
                "metadata": {"source": "shop-store", "order_id": str(order_id)},
                "payment_status": "paid",
                "payment_intent": f"pi_{session_id}",
                "amount_total": amount + (tax or 0),
                "total_details": {"amount_tax": tax or 0},
            },
        )
        assert r.status_code == 200, r.text
        return order_id

    def buy(self, cart, **kw):
        """Order and pay. Returns (order id, secret link token)."""
        r = self.checkout(cart, **kw)
        assert r.status_code == 201, r.text
        return self.pay(), r.json()["order_url"].rsplit("/", 1)[1]


def stripe_event(client, kind, obj, event_id=None, secret=WEBHOOK_SECRET):
    payload = json.dumps(
        {"id": event_id or f"evt_{uuid.uuid4().hex}", "type": kind, "data": {"object": obj}}
    )
    now = int(time.time())
    signature = hmac.new(secret.encode(), f"{now}.{payload}".encode(), hashlib.sha256).hexdigest()
    return client.post(
        "/api/webhooks/stripe",
        content=payload,
        headers={"stripe-signature": f"t={now},v1={signature}"},
    )


@pytest.fixture
def shopper(anon):
    return Shopper(anon)
