"""Starter categories for a new store, and sample data for development and demos."""

import random
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import delete, func, select

from app.config import get_settings
from app.container import wire
from app.core.models import DocumentCounter
from app.core.schemas import slugify
from app.core.security import hash_password
from app.db import session_scope
from app.modules.catalog.models import Category, Part, PartNumber
from app.modules.catalog.schemas import PartIn
from app.modules.catalog.service import PartEditor
from app.modules.identity.models import User
from app.modules.inventory.models import StockLevel, StockMovement, Vendor
from app.modules.inventory.public import Inventory, Receipt
from app.modules.notifications.models import OutboxEmail
from app.modules.orders.checkout import Buyer, CartLine, CartPricer, PlaceOrder
from app.modules.orders.fulfillment import Fulfillment
from app.modules.orders.models import Customer, Order, Return
from app.modules.orders.returns import Returns
from app.modules.payments.gateway import DEMO_INTENT, DemoGateway
from app.modules.payments.models import Payment, Refund
from app.modules.payments.public import Payments
from app.modules.store.models import Inquiry
from app.modules.store.public import get_store

CATEGORIES = (
    "Brakes", "Engine", "Filters", "Cooling", "Electrical", "Lighting", "Suspension", "Steering",
    "Transmission", "Exhaust", "Body and Mirrors", "Wheels and Tires", "Interior", "Fluids",
)  # fmt: skip


def setup_shop() -> dict:
    """Safe to run more than once. Everything here can be edited in the dashboard."""
    added = 0
    with session_scope() as db:
        get_store(db)
        have = set(db.scalars(select(Category.slug)))
        for n, name in enumerate(CATEGORIES):
            if slugify(name) not in have:
                db.add(Category(name=name, slug=slugify(name), position=n))
                added += 1
    return {"ok": True, "categories_added": added}


# name, brand, number, cross, category, condition, grade, price, compare, core, cost, qty, lb, fits
DEMO = [
    ("Front Ceramic Brake Pads", "Brembo", "P28078N", "45022-TBA-A00, D1578", "Brakes", "new", None, 5499, 6899, 0, 2850, 14, 4.5, "2016-2021 Honda Civic; 2019-2022 Honda Insight"),
    ("Front Brake Rotor", "Centric", "120.40091", "45251-TBA-A00", "Brakes", "new", None, 4875, None, 0, 2410, 18, 17, "2016-2021 Honda Civic"),
    ("Remanufactured Brake Caliper, Front Left", "Cardone", "18-B5405", "47750-0C010", "Brakes", "refurbished", None, 8900, None, 4500, 4200, 5, 11, "2007-2021 Toyota Tundra"),
    ("Alternator 150A", "Denso", "210-1191", "27060-0V210, 27060-36010", "Electrical", "refurbished", None, 18995, 23900, 5000, 9800, 6, 13, "2012-2017 Toyota Camry (2.5L); 2013-2018 Toyota RAV4 (2.5L)"),
    ("AGM Battery, Group 35", "Odyssey", "35-PC1400T", "", "Electrical", "new", None, 28900, None, 2200, 19800, 4, 52, "2013-2018 Subaru Forester; 2015-2019 Subaru Outback"),
    ("Oil Filter", "Bosch", "3330", "15400-PLM-A02, PH7317", "Filters", "new", None, 849, None, 0, 320, 85, 0.8, "2001-2021 Honda Civic; 2003-2022 Honda Accord; 2002-2022 Honda CR-V"),
    ("Engine Air Filter", "K&N", "33-5044", "17220-5AA-A00", "Filters", "new", None, 5999, None, 0, 3600, 9, 1.2, "2016-2021 Honda Civic (1.5L)"),
    ("Cabin Air Filter", "Fram", "CF10134", "80292-SDA-A01", "Filters", "new", None, 1695, None, 0, 640, 32, 0.6, "2006-2021 Honda Civic; 2003-2017 Honda Accord; 2007-2016 Honda CR-V"),
    ("Headlight Assembly, Right (LED)", "OEM", "33100-TBA-A11", "", "Lighting", "used", "A", 21500, 42000, 0, 9500, 1, 9, "2016-2018 Honda Civic"),
    ("Tail Light, Left", "OEM", "81561-06640", "", "Lighting", "used", "B", 7800, None, 0, 2500, 2, 6, "2015-2017 Toyota Camry"),
    ("Side Mirror, Left, Heated", "OEM", "FL3Z-17683-AA", "", "Body and Mirrors", "used", "A", 14500, None, 0, 5200, 1, 8, "2015-2020 Ford F-150"),
    ("Front Bumper Cover", "OEM", "52119-06973", "", "Body and Mirrors", "used", "B", 18500, None, 0, 6000, 1, 24, "2015-2017 Toyota Camry"),
    ("Radiator", "Spectra Premium", "CU13394", "19010-5A2-A01", "Cooling", "new", None, 15900, None, 0, 8800, 3, 15, "2013-2017 Honda Accord (2.4L)"),
    ("Water Pump", "Aisin", "WPT-190", "16100-39466", "Cooling", "new", None, 8450, 9900, 0, 4700, 7, 5, "2007-2017 Toyota Camry (3.5L); 2008-2018 Toyota Highlander (3.5L)"),
    ("Front Strut Assembly, Left", "KYB", "SR4535", "51621-TBA-A01", "Suspension", "new", None, 16800, None, 0, 9900, 4, 21, "2016-2021 Honda Civic"),
    ("Front Lower Control Arm, Right", "Moog", "RK622754", "", "Suspension", "new", None, 9700, None, 0, 5100, 0, 9, "2012-2018 Ford Focus"),
    ("Iridium Spark Plug", "NGK", "97506", "ILZKR7B11, 12290-R48-H01", "Engine", "new", None, 1249, None, 0, 690, 64, 0.2, "2012-2015 Honda Civic (1.8L); 2013-2017 Honda Accord (2.4L)"),
    ("2.0L Engine Assembly, 62k miles", "OEM", "K20C2", "", "Engine", "used", "A", 165000, None, 0, 82000, 1, 310, "2016-2021 Honda Civic (2.0L)"),
    ("18 in Alloy Wheel", "OEM", "42700-TBA-L92", "", "Wheels and Tires", "used", "B", 13500, None, 0, 5500, 4, 26, "2016-2021 Honda Civic"),
    ("Full Synthetic 5W-30, 5 qt", "Mobil 1", "120764", "", "Fluids", "new", None, 2899, None, 0, 2050, 24, 10, ""),
]  # fmt: skip
PHOTOS = Path(__file__).parent / "demo_photos"  # drawn for this project, one per part
SUPPLIERS = ("Metro Parts Supply (sample)", "Riverside Auto Salvage (sample)")


def _photo(number: str) -> bytes:
    return (PHOTOS / f"{number}.jpg").read_bytes()


def _demo_parts(db, user) -> int:
    from app.modules.catalog.domain import parse_fits

    vendor = Vendor(name=SUPPLIERS[0], phone="555-0142", email="orders@example.com")
    salvage = Vendor(name=SUPPLIERS[1], phone="555-0177")
    db.add_all([vendor, salvage])
    db.flush()
    categories = {c.name: c.id for c in db.scalars(select(Category))}
    editor, inventory = PartEditor(db), Inventory(db)
    added = 0
    for n, row in enumerate(DEMO):
        (
            name,
            brand,
            number,
            cross,
            category,
            condition,
            grade,
            price,
            was,
            core,
            cost,
            qty,
            lb,
            fits,
        ) = row
        mine = db.scalar(
            select(Part)
            .join(Part.numbers)
            .where(PartNumber.number == number, PartNumber.kind == "main")
        )
        if mine:  # the store already sells it: leave it alone, apart from a missing picture
            if not mine.photos:
                editor.add_photo(mine, _photo(number), "image/jpeg")
            continue
        used = condition == "used"
        part = editor.create(
            PartIn(
                name=name, brand=brand, part_number=number,
                cross_numbers=[x.strip() for x in cross.split(",") if x.strip()],
                category_id=categories[category], condition=condition, grade=grade,
                condition_note="Light shelf wear. Tested before removal." if used else None,
                description=f"{name} by {brand}. Check the vehicle list below or enter your VIN to be sure it fits.",
                status="active", price_cents=price, compare_at_cents=was, core_charge_cents=core,
                weight_oz=round(lb * 16), length_in=14, width_in=10, height_in=8,
                pickup_only=lb > 150, universal=not fits, warranty_months=3 if used else 12,
                vendor_id=(salvage if used else vendor).id,
                fitments=[f.__dict__ for f in parse_fits(fits)], bin=f"{'ABCD'[n % 4]}-{n + 1:02d}",
                reorder_at=None if used else 4,
            ),
            user,
        )  # fmt: skip
        editor.add_photo(part, _photo(number), "image/jpeg")
        added += 1
        if qty:
            inventory.receive(
                [Receipt(part.id, qty, cost)], user_id=user.id, vendor_id=part.vendor_id
            )
    return added


PEOPLE = [
    ("Jordan Reyes", "jordan@example.com", "214 Maple St", "Austin", "TX", "78702"),
    ("Sam Whitfield", "sam@example.com", "9 Harbor Rd", "Portland", "ME", "04101"),
    ("Priya Nair", "priya@example.com", "1580 Lakeview Dr", "Columbus", "OH", "43215"),
    ("Chris Delgado", "chris@example.com", "77 Mission Ave", "Fresno", "CA", "93701"),
    ("Morgan Ellis", "morgan@example.com", "402 Birch Ln", "Atlanta", "GA", "30309"),
]


def _demo_orders(db, user) -> None:
    rng = random.Random(7)  # noqa: S311 - demo data, the same every time
    sample = select(Vendor.id).where(Vendor.name.in_(SUPPLIERS))
    ids = db.scalars(
        select(Part.id)
        .where(Part.pickup_only.is_(False), Part.vendor_id.in_(sample))
        .order_by(Part.id)
    ).all()
    now = datetime.now(UTC)
    payments = Payments(db, DemoGateway())
    for n in range(16):
        stock = Inventory(db).available(list(ids))
        choices = [i for i in ids if stock[i] > 2]
        cart = [
            CartLine(i, rng.choice((1, 1, 2)))
            for i in rng.sample(choices, rng.choice((1, 1, 2, 3)))
        ]
        person = PEOPLE[n % len(PEOPLE)]
        name, email, line1, city, state, postal = person
        method = "pickup" if n % 7 == 5 else "ship"
        quote = CartPricer(db).quote(cart, method, state)
        PlaceOrder(db, payments=payments).run(
            cart, Buyer(name, email, "555-0100", line1, None, city, state, postal, vehicle="2018 Honda Civic"),
            method, expected_total=quote["total_cents"], key=f"demo-order-{n:08d}",
        )  # fmt: skip
        payment = db.scalar(select(Payment).order_by(Payment.id.desc()).limit(1))
        payments.paid(payment.session_id, f"{DEMO_INTENT}{payment.id}", payment.amount_cents, None)
        order = db.get(Order, payment.order_id)
        order.placed_at = now - timedelta(days=(15 - n) * 1.7, hours=rng.randint(0, 6))
        db.flush()  # the steps below lock and reread the order
        work = Fulfillment(db)
        if n < 11 and method == "ship":
            work.ship(order.id, user, "UPS", f"1Z999AA1{n:010d}")
            if n < 8:
                work.delivered(order.id, user)
                order.delivered_at = order.placed_at + timedelta(days=4)
            order.shipped_at = order.placed_at + timedelta(days=1)
        elif n < 11:
            work.ready(order.id, user)
            work.picked_up(order.id, user)
        elif n in (12, 13) and order.method == "ship":
            work.pack(order.id, user)
        db.flush()


SAMPLE_STORE = {
    "tagline": "New and used parts that fit the first time.",
    "phone": "(555) 010-0199", "email": "store@example.com", "address_line1": "120 Foundry St",
    "city": "Austin", "state": "TX", "postal_code": "78702",
    "tax_rate": Decimal("8.25"), "tax_state": "TX",
    "hours": {d: {"open": "08:00", "close": "18:00"} for d in ("mon", "tue", "wed", "thu", "fri")}
    | {"sat": {"open": "09:00", "close": "14:00"}, "sun": None},
    "pickup_instructions": "Use the side door on 3rd St and ring the bell.",
    "about_text": "We buy, test, and sell auto parts.\n\nEvery used part is inspected, graded, "
    "and photographed before it's listed.",
    "returns_policy": "Return unused parts within 30 days for a refund. Parts must be clean and in "
    "their original box. Core deposits are refunded when we receive your old part.",
    "shipping_policy": "Orders placed before 2 PM on a weekday ship the same day.",
}  # fmt: skip
# These only make sense as a set, so they're filled in together or not at all.
ADDRESS = ("address_line1", "city", "state", "postal_code", "tax_rate", "tax_state")
EMPTY = {"hours": {}, "tax_rate": Decimal(0)}


def _fill_store(store) -> None:
    """Sample details for whatever the owner hasn't filled in."""
    has_address = any(getattr(store, f) for f in ADDRESS)
    for field, value in SAMPLE_STORE.items():
        if not getattr(store, field) and not (field in ADDRESS and has_address):
            setattr(store, field, value)


def _demo_extras(db) -> None:
    """Something waiting on the Returns and Messages screens."""
    order = db.scalar(select(Order).where(Order.status == "delivered").order_by(Order.id.desc()))
    Returns(db).request(order, {order.items[0].id: 1}, "Ordered the wrong size. Box is unopened.")
    db.add(
        Inquiry(
            name="Taylor Brooks", email="taylor@example.com", phone="555-0163",
            vehicle="2014 Toyota Camry 2.5L",
            message="Do you have a passenger side tail light for this car, and can I pick it up Saturday?",
        )
    )  # fmt: skip


def _fill(db, user) -> int:
    store = get_store(db)
    _fill_store(store)
    notify, store.notify_by_email = store.notify_by_email, False
    added = _demo_parts(db, user)
    _demo_orders(db, user)
    _demo_extras(db)
    db.flush()
    store.notify_by_email = notify
    return added


def seed_demo() -> dict:
    """Development: a full store and a login to go with it."""
    wire()
    setup_shop()
    with session_scope() as db:
        if db.scalar(select(func.count()).select_from(Part)):
            return {"ok": False, "error": "The store already has parts; demo data was not added."}
        get_store(db).name = "Ironside Auto Parts"
        user = User(
            email="demo@example.com",
            name="Demo Owner",
            role="owner",
            password_hash=hash_password("demo-password-123"),
        )
        db.add(user)
        db.flush()
        _fill(db, user)
    return {"ok": True, "login": "demo@example.com / demo-password-123"}


def load_demo() -> dict:
    """Fill a store that isn't open yet with samples, so it can be shown to people. Adds no
    login, and keeps anything the owner already entered."""
    if not get_settings().demo:
        return {"ok": False, "error": "Turn on demo mode first (DEMO_MODE=true)."}
    wire()
    setup_shop()
    with session_scope() as db:
        if db.scalar(select(Vendor.id).where(Vendor.name.in_(SUPPLIERS))):
            return {"ok": False, "error": "The samples are already loaded."}
        owner = db.scalar(
            select(User).where(User.role == "owner", User.is_active).order_by(User.id)
        )
        if owner is None:
            return {"ok": False, "error": "Create the owner login first."}
        return {"ok": True, "parts_added": _fill(db, owner)}


def clear_demo() -> dict:
    """Before opening: remove sample parts and every practice order. Keeps logins, settings,
    and parts the owner added, and puts back any of their stock that practice orders used."""
    if not get_settings().demo:
        return {"ok": False, "error": "Only possible in demo mode, before live payments."}
    wire()
    with session_scope() as db:
        sold = db.execute(
            select(StockMovement.part_id, func.sum(StockMovement.quantity))
            .where(StockMovement.order_id.is_not(None))
            .group_by(StockMovement.part_id)
        ).all()
        for part_id, change in sold:
            db.get(StockLevel, part_id, with_for_update=True).on_hand -= int(change)
        db.flush()
        db.execute(delete(StockMovement).where(StockMovement.order_id.is_not(None)))
        orders = db.scalar(select(func.count()).select_from(Order))
        for model in (Return, Refund, Payment, Order, Customer):
            db.execute(delete(model))
        db.execute(delete(OutboxEmail).where(OutboxEmail.entity_type == "order"))
        db.execute(delete(Inquiry).where(Inquiry.email.endswith("@example.com")))
        db.execute(delete(DocumentCounter))
        sample = select(Vendor.id).where(Vendor.name.in_(SUPPLIERS))
        parts = db.execute(delete(Part).where(Part.vendor_id.in_(sample))).rowcount
        db.execute(delete(Vendor).where(Vendor.name.in_(SUPPLIERS)))
        store = get_store(db)
        for field, value in SAMPLE_STORE.items():
            if getattr(store, field) == value:
                setattr(store, field, EMPTY.get(field))
    return {"ok": True, "parts_removed": parts, "orders_removed": orders}
