"""The carrier boundary. Shippo buys USPS, UPS, and FedEx labels with one account. Without a
Shippo key, staff type in tracking numbers; outside production a pretend carrier stands in."""

import json
import secrets
import urllib.error
import urllib.request
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from typing import Protocol

import structlog

from app.config import get_settings
from app.core.errors import AppError

log = structlog.get_logger()


class CarrierError(AppError):
    status_code = 502
    code = "carrier_error"


class LabelsUnavailable(AppError):
    status_code = 409
    code = "labels_unavailable"


@dataclass(frozen=True)
class ShipAddress:
    name: str
    street1: str
    street2: str | None
    city: str
    state: str
    zip: str
    phone: str | None = None
    email: str | None = None


@dataclass(frozen=True)
class Parcel:
    weight_oz: int
    length_in: int
    width_in: int
    height_in: int


@dataclass(frozen=True)
class Rate:
    id: str
    carrier: str
    service: str
    cents: int
    days: int | None


@dataclass(frozen=True)
class Label:
    provider_id: str
    carrier: str
    service: str | None
    tracking_number: str
    tracking_url: str | None
    cost_cents: int | None


class Carrier(Protocol):
    def rates(self, sender: ShipAddress, to: ShipAddress, parcel: Parcel) -> list[Rate]: ...
    def buy(self, rate_id: str) -> Label: ...
    def label_url(self, provider_id: str) -> str: ...
    def void(self, provider_id: str) -> None: ...


class ShippoCarrier:
    BASE = "https://api.goshippo.com"

    def __init__(self, token: str):
        self.token = token

    def _call(self, method: str, path: str, body: dict | None = None) -> dict:
        req = urllib.request.Request(  # noqa: S310 - fixed https host
            self.BASE + path,
            data=json.dumps(body).encode() if body is not None else None,
            method=method,
            headers={
                "Authorization": f"ShippoToken {self.token}",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as r:  # noqa: S310
                return json.loads(r.read())
        except urllib.error.HTTPError as exc:
            detail = exc.read()[:500].decode(errors="replace")
            log.warning("shippo_error", status=exc.code, detail=detail)
            raise CarrierError(
                "The shipping service refused that request. Check the store's and the customer's "
                "addresses, and the box size."
            ) from exc
        except (OSError, ValueError) as exc:
            raise CarrierError(
                "The shipping service isn't answering. Try again in a minute, or enter a tracking "
                "number by hand."
            ) from exc

    @staticmethod
    def _address(a: ShipAddress) -> dict:
        return {
            "name": a.name, "street1": a.street1, "street2": a.street2 or "", "city": a.city,
            "state": a.state, "zip": a.zip, "country": "US", "phone": a.phone or "", "email": a.email or "",
        }  # fmt: skip

    def rates(self, sender, to, parcel) -> list[Rate]:
        data = self._call(
            "POST",
            "/shipments/",
            {
                "address_from": self._address(sender),
                "address_to": self._address(to),
                "parcels": [
                    {
                        "length": str(parcel.length_in), "width": str(parcel.width_in),
                        "height": str(parcel.height_in), "distance_unit": "in",
                        "weight": str(parcel.weight_oz), "mass_unit": "oz",
                    }
                ],
                "async": False,
            },
        )  # fmt: skip
        found = [
            Rate(
                r["object_id"],
                r["provider"],
                (r.get("servicelevel") or {}).get("name") or "",
                int(Decimal(r["amount"]) * 100),
                r.get("estimated_days"),
            )
            for r in data.get("rates") or []
        ]
        if not found:
            notes = "; ".join(m.get("text", "") for m in data.get("messages") or [])[:300]
            raise CarrierError(f"No carrier offered a price for this box. {notes}".strip())
        return sorted(found, key=lambda r: r.cents)

    def buy(self, rate_id: str) -> Label:
        t = self._call(
            "POST",
            "/transactions/",
            {"rate": rate_id, "label_file_type": "PDF_4x6", "async": False},
        )
        if t.get("status") != "SUCCESS":
            notes = "; ".join(m.get("text", "") for m in t.get("messages") or [])[:300]
            raise CarrierError(f"The label wasn't bought. {notes}".strip())
        rate = self._call("GET", f"/rates/{rate_id}")
        return Label(
            t["object_id"],
            rate.get("provider") or "Carrier",
            (rate.get("servicelevel") or {}).get("name"),
            t["tracking_number"],
            t.get("tracking_url_provider"),
            int(Decimal(rate["amount"]) * 100) if rate.get("amount") else None,
        )

    def label_url(self, provider_id: str) -> str:
        # Shippo's label links expire, so ask for a fresh one each time.
        return self._call("GET", f"/transactions/{provider_id}")["label_url"]

    def void(self, provider_id: str) -> None:
        self._call("POST", "/refunds/", {"transaction": provider_id, "async": False})


class DemoCarrier:
    def rates(self, sender, to, parcel) -> list[Rate]:
        lb = parcel.weight_oz / 16
        rate = lambda carrier, service, cents, days: Rate(f"demo:{carrier}:{cents}", carrier, service, cents, days)  # noqa: E731, E501
        return [
            rate("USPS", "Ground Advantage", 650 + int(lb * 45), 4),
            rate("UPS", "Ground", 890 + int(lb * 40), 3),
            rate("FedEx", "2Day", 2150 + int(lb * 110), 2),
        ]

    def buy(self, rate_id: str) -> Label:
        _, carrier, cents = rate_id.split(":")
        number = f"9400{secrets.randbelow(10**18):018d}"
        return Label(
            f"demo_{secrets.token_hex(8)}", carrier, "Demo label", number, None, int(cents)
        )

    def label_url(self, provider_id: str) -> str:
        return ""  # the order page offers the packing slip instead

    def void(self, provider_id: str) -> None:
        return None


_override: Carrier | None = None


def set_carrier(carrier: Carrier | None) -> None:
    global _override
    _override = carrier
    _shippo.cache_clear()


@lru_cache
def _shippo() -> ShippoCarrier:
    return ShippoCarrier(get_settings().shippo_api_token.get_secret_value())


def get_carrier() -> Carrier:
    if _override is not None:
        return _override
    s = get_settings()
    if s.shippo_api_token.get_secret_value():
        return _shippo()
    if not s.is_production:
        return DemoCarrier()
    raise LabelsUnavailable(
        "Buying labels isn't set up. Enter the carrier and tracking number instead."
    )


def labels_available() -> bool:
    try:
        get_carrier()
    except LabelsUnavailable:
        return False
    return True
