"""From cart to payment page.

The order, its stock hold, and its payment page are made in one transaction: if any step
fails, nothing is kept and nothing is held. The browser's cart is only a wish list, so every
price, limit, and total is worked out here."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.errors import AppError, Conflict
from app.core.security import new_token
from app.modules.catalog.public import Catalog, PartInfo
from app.modules.inventory.public import Inventory
from app.modules.orders.common import order_url
from app.modules.orders.domain import PricedLine, TaxRule, Totals, totals
from app.modules.orders.models import Order, OrderItem
from app.modules.payments.public import Address, CheckoutRequest, Line, Payments
from app.modules.payments.public import available as payments_available
from app.modules.shipping.public import RateRules, delivery_price
from app.modules.store.public import Store, get_store


@dataclass(frozen=True)
class CartLine:
    part_id: int
    quantity: int


@dataclass(frozen=True)
class Buyer:
    name: str
    email: str
    phone: str | None
    line1: str | None = None
    line2: str | None = None
    city: str | None = None
    state: str | None = None
    postal_code: str | None = None
    vehicle: str | None = None
    note: str | None = None
    wants_reminder: bool = False


class CartPricer:
    """Turns wanted parts into current prices. Shared by the cart page and the checkout, so
    the customer always pays what the cart showed or is told that it changed."""

    def __init__(
        self, db: Session, catalog: Catalog | None = None, inventory: Inventory | None = None
    ):
        self.store = get_store(db)
        self.catalog = catalog or Catalog(db)
        self.inventory = inventory or Inventory(db)

    def parts(self, cart: list[CartLine]) -> dict[int, PartInfo]:
        return {k: p for k, p in self.catalog.parts([c.part_id for c in cart]).items() if p.on_sale}

    def price(self, lines: list[tuple[PartInfo, int]], method: str, state: str | None) -> Totals:
        priced = [PricedLine(n, p.price_cents, p.core_charge_cents) for p, n in lines]
        shipping = 0
        if method == "ship" and lines:
            goods = sum(x.quantity * x.unit_cents for x in priced)
            weight = sum(p.weight_oz * n for p, n in lines)
            shipping = delivery_price(rate_rules(self.store), goods, weight, state)
        return totals(priced, shipping, tax_rule(self.store, method, state))

    def quote(self, cart: list[CartLine], method: str, state: str | None) -> dict:
        parts = self.parts(cart)
        stock = self.inventory.available(list(parts))
        lines, buying = [], []
        for c in cart:
            p = parts.get(c.part_id)
            if p is None:
                lines.append({"part_id": c.part_id, "quantity": 0, "problem": "gone"})
                continue
            quantity = min(c.quantity, stock[p.id])
            problem = "sold_out" if quantity == 0 else "fewer" if quantity < c.quantity else None
            if method == "ship" and p.pickup_only:
                problem = problem or "pickup_only"
            lines.append(
                {
                    "part_id": p.id, "quantity": quantity, "problem": problem, "name": p.name,
                    "slug": p.slug, "sku": p.sku, "price_cents": p.price_cents,
                    "core_charge_cents": p.core_charge_cents, "available": min(stock[p.id], 99),
                    "pickup_only": p.pickup_only,
                    "thumb_url": f"/{p.thumb_key}" if p.thumb_key else None,
                }
            )  # fmt: skip
            if quantity:
                buying.append((p, quantity))
        t = self.price(buying, method, state)
        tax_known = self.store.tax_mode == "manual" and (method == "pickup" or state is not None)
        free_over = self.store.ship_free_over_cents
        return {
            "lines": lines, "goods_cents": t.goods, "cores_cents": t.cores, "shipping_cents": t.shipping,
            "tax_cents": t.tax if tax_known else None, "total_cents": t.total,
            "free_shipping_in_cents": max(free_over - t.goods, 0) if free_over is not None else None,
            "pickup_enabled": self.store.pickup_enabled,
        }  # fmt: skip


def rate_rules(s: Store) -> RateRules:
    return RateRules(
        flat_cents=s.ship_flat_cents, free_over_cents=s.ship_free_over_cents,
        heavy_over_lb=s.ship_heavy_over_lb, heavy_cents=s.ship_heavy_cents,
        remote=s.ship_remote, remote_cents=s.ship_remote_cents,
    )  # fmt: skip


def tax_rule(s: Store, method: str, state: str | None) -> TaxRule:
    if s.tax_mode == "stripe":
        return TaxRule(None, True, s.tax_shipping)
    here = bool(s.tax_state) and (method == "pickup" or state == s.tax_state)
    return TaxRule(s.tax_rate, here, s.tax_shipping)


class PlaceOrder:
    def __init__(
        self,
        db: Session,
        pricer: CartPricer | None = None,
        inventory: Inventory | None = None,
        payments: Payments | None = None,
    ):
        self.db = db
        self.pricer = pricer or CartPricer(db)
        self.inventory = inventory or Inventory(db)
        self.payments = payments or Payments(db)

    def run(
        self, cart: list[CartLine], buyer: Buyer, method: str, *, expected_total: int, key: str
    ) -> dict:
        """Returns where to send the customer: {"pay_url", "order_url"}."""
        again = self.db.scalar(select(Order).where(Order.idempotency_key == key))
        if again:
            return self._answer(again)
        store = self.pricer.store
        self._check_open(store, method)
        parts = self.pricer.parts(cart)
        if any(c.part_id not in parts for c in cart):
            raise Conflict("A part in your cart isn't for sale anymore.", code="cart_changed")
        lines = [(parts[c.part_id], c.quantity) for c in cart]
        if method == "ship" and any(p.pickup_only for p, _ in lines):
            raise Conflict("Your cart has a part that can only be picked up.", code="cart_changed")
        price = self.pricer.price(lines, method, buyer.state)
        if price.total != expected_total:
            raise Conflict(
                "A price in your cart just changed. Check the new total, then try again.",
                code="cart_changed",
            )
        order = self._save(lines, buyer, method, price, key)
        now = datetime.now(UTC)
        s = get_settings()
        page_closes = now + timedelta(minutes=s.checkout_minutes)
        # Held a little past the payment page, so a last-second payment still has its stock.
        hold_ends = page_closes + timedelta(minutes=s.checkout_hold_grace_minutes)
        self.inventory.reserve(order.id, {p.id: n for p, n in lines}, hold_ends)
        self.payments.start(self._request(store, order, page_closes))
        return self._answer(order)

    def _check_open(self, store: Store, method: str) -> None:
        if not store.online_payments_enabled or not payments_available():
            phone = f" at {store.phone}" if store.phone else ""
            raise Conflict(
                f"Online ordering is paused right now. Please call us{phone} to order.",
                code="payments_unavailable",
            )
        if method == "pickup" and not store.pickup_enabled:
            raise Conflict("Store pickup isn't available right now.", code="cart_changed")

    def _save(self, lines, buyer: Buyer, method: str, price: Totals, key: str) -> Order:
        ship = method == "ship"
        order = Order(
            public_token=new_token(), idempotency_key=key, method=method, name=buyer.name,
            email=buyer.email, phone=buyer.phone, vehicle=buyer.vehicle, customer_note=buyer.note,
            wants_reminder=buyer.wants_reminder,
            ship_line1=buyer.line1 if ship else None, ship_line2=buyer.line2 if ship else None,
            ship_city=buyer.city if ship else None, ship_state=buyer.state if ship else None,
            ship_postal_code=buyer.postal_code if ship else None,
            goods_cents=price.goods, cores_cents=price.cores, shipping_cents=price.shipping,
            tax_cents=price.tax, total_cents=price.total,
            items=[
                OrderItem(
                    part_id=p.id, sku=p.sku, name=p.name, slug=p.slug, thumb_key=p.thumb_key,
                    quantity=n, unit_cents=p.price_cents, core_cents=p.core_charge_cents,
                )
                for p, n in lines
            ],
        )  # fmt: skip
        self.db.add(order)
        self.db.flush()
        return order

    def _request(self, store: Store, order: Order, closes: datetime) -> CheckoutRequest:
        lines = [Line(i.name, i.quantity, i.unit_cents) for i in order.items]
        lines += [
            Line(f"Refundable core deposit: {i.name}", i.quantity, i.core_cents)
            for i in order.items if i.core_cents
        ]  # fmt: skip
        return CheckoutRequest(
            order_id=order.id, reference=f"{store.name} order", email=order.email, lines=lines,
            shipping_cents=order.shipping_cents, tax_cents=order.tax_cents,
            tax_address=self._tax_address(store, order), success_url=f"{order_url(order)}?paid=1",
            cancel_url=f"{get_settings().public_base_url.rstrip('/')}/cart", expires_at=closes,
        )  # fmt: skip

    @staticmethod
    def _tax_address(store: Store, order: Order) -> Address | None:
        """Tax is set by where the customer receives the goods: their door, or our counter."""
        if order.tax_cents is not None:
            return None
        if order.method == "ship":
            return Address(
                order.name, order.ship_line1, order.ship_line2, order.ship_city, order.ship_state,
                order.ship_postal_code,
            )  # fmt: skip
        if not (store.address_line1 and store.city and store.state and store.postal_code):
            raise AppError("Store pickup needs the store's address in Settings.", status_code=409)
        return Address(
            order.name,
            store.address_line1,
            store.address_line2,
            store.city,
            store.state,
            store.postal_code,
        )

    def _answer(self, order: Order) -> dict:
        return {
            "pay_url": self.payments.pay_url(order.id) or order_url(order),
            "order_url": order_url(order),
        }
