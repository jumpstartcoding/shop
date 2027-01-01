"""Smoke-test the Lambda container image through the AWS Lambda Runtime Interface Emulator.

CI starts the image with the emulator (see .github/workflows/ci.yml), then runs:

    python infra/scripts/lambda_smoke.py http://127.0.0.1:9000 cf-test-secret

It drives the app exactly as Lambda would: direct task invocations and Function URL
(payload v2) events, including cookies, CSRF, the
origin secret, a whole order from checkout to shipping, a queue message, and a PDF.
Standard library only.
"""

import base64
import json
import sys
import urllib.request

BASE = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://127.0.0.1:9000"
SECRET = sys.argv[2] if len(sys.argv) > 2 else "cf-test-secret"
URL = f"{BASE}/2015-03-31/functions/function/invocations"
cookies: dict[str, str] = {}


def invoke(payload: dict) -> dict:
    req = urllib.request.Request(URL, json.dumps(payload).encode())
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def http(method: str, path: str, body=None, secret: str | None = SECRET):
    headers = {
        "host": "abc.lambda-url.us-east-1.on.aws",
        "content-type": "application/json",
        "x-viewer-ip": "203.0.113.9",
        "x-forwarded-for": "6.6.6.6, 130.176.0.1",
    }
    if secret:
        headers["x-origin-secret"] = secret
    if "shop_csrf" in cookies:
        headers["x-csrf-token"] = cookies["shop_csrf"]
    raw = json.dumps(body).encode() if body is not None else None
    event = {
        "version": "2.0",
        "routeKey": "$default",
        "rawPath": path,
        "rawQueryString": "",
        "cookies": [f"{k}={v}" for k, v in cookies.items()],
        "headers": headers,
        "requestContext": {
            "accountId": "anonymous",
            "apiId": "abc",
            "domainName": "abc.lambda-url.us-east-1.on.aws",
            "domainPrefix": "abc",
            "http": {
                "method": method,
                "path": path,
                "protocol": "HTTP/1.1",
                "sourceIp": "130.176.0.1",
                "userAgent": "Amazon CloudFront",
            },
            "requestId": "smoke",
            "routeKey": "$default",
            "stage": "$default",
            "time": "15/Oct/2026:00:00:00 +0000",
            "timeEpoch": 0,
        },
        "body": base64.b64encode(raw).decode() if raw else None,
        "isBase64Encoded": bool(raw),
    }
    r = invoke(event)
    for c in r.get("cookies", []):
        k, v = c.split(";")[0].split("=", 1)
        cookies[k] = v
    data = r.get("body") or ""
    data = base64.b64decode(data) if r.get("isBase64Encoded") else data.encode()
    return r["statusCode"], r.get("headers", {}), data


def check(label: str, ok: bool, detail="") -> None:
    print(("PASS " if ok else "FAIL ") + label + (f": {detail}" if detail else ""))
    if not ok:
        sys.exit(1)


r = invoke({"task": "migrate"})
check("migrations", r.get("ok") is True, r)

r = invoke({"task": "doctor"})
status = {c["id"]: c["status"] for c in r["checks"]}
for id in ("database", "migrations", "storage", "pdf"):
    check(f"doctor {id}", status[id] == "ok", [c for c in r["checks"] if c["id"] == id])

check("setup_shop", invoke({"task": "setup_shop"}).get("ok") is True)
r = invoke(
    {
        "task": "create_admin",
        "email": "owner@example.com",
        "name": "Owner",
        "password": "smoke-test-password",
    }
)
check("create_admin", r.get("ok") is True, r)

check("direct call without origin secret is refused", http("GET", "/api/health", secret=None)[0] == 403)
check("health", http("GET", "/api/health")[0] == 200)
s, _, b = http("GET", "/api/public/store")
check("public store data", s == 200 and "name" in json.loads(b))

s, _, b = http(
    "POST", "/api/auth/login", {"email": "owner@example.com", "password": "smoke-test-password"}
)
check("login sets session + csrf cookies", s == 200 and {"shop_session", "shop_csrf"} <= set(cookies))

part = {
    "name": "Smoke test brake pads",
    "status": "active",
    "price_cents": 5000,
    "weight_oz": 32,
    "fitments": [{"year_from": 2015, "year_to": 2018, "make": "Honda", "model": "Civic"}],
}
s, _, b = http("POST", "/api/parts", part)
check("create part", s == 201, b[:200])
part = json.loads(b)
line = {"part_id": part["id"], "quantity": 3, "unit_cost_cents": 2000}
check("receive stock", http("POST", "/api/stock/receive", {"lines": [line]})[0] == 204)

s, h, b = http("GET", f"/parts/{part['slug']}")
check("product page", s == 200 and b"Smoke test brake pads" in b and "text/html" in h["content-type"])

items = [{"part_id": part["id"], "quantity": 1}]
s, _, b = http("POST", "/api/public/cart/quote", {"items": items, "method": "ship", "state": "TX"})
check("cart quote", s == 200, b[:200])
order = {
    "items": items,
    "method": "ship",
    "name": "Smoke Test",
    "email": "smoke@example.com",
    "phone": "555-010-0100",
    "address": {"line1": "5 Oak Ave", "city": "Dallas", "state": "TX", "postal_code": "75201"},
    "expected_total_cents": json.loads(b)["total_cents"],
    "idempotency_key": "smoke-test-order-0001",
}
s, _, b = http("POST", "/api/public/checkout", order)
check("checkout", s == 201, b[:200])
out = json.loads(b)
session = out["pay_url"].rsplit("/", 1)[1]
token = out["order_url"].rsplit("/", 1)[1]
check("pretend payment", http("POST", f"/api/public/demo-pay/{session}", {"paid": True})[0] == 204)
s, _, b = http("GET", f"/api/public/orders/{token}")
check("order is paid", s == 200 and json.loads(b)["status"] == "processing", b[:200])

s, h, b = http("GET", f"/api/public/orders/{token}/receipt.pdf")
check(
    "receipt PDF through Lambda",
    s == 200 and h.get("content-type") == "application/pdf" and b.startswith(b"%PDF"),
    f"{len(b)} bytes",
)

record = {"messageId": "m1", "eventSource": "aws:sqs", "body": json.dumps({"kind": "nonsense"})}
r = invoke({"Records": [record]})
check("a bad queue message goes back to the queue", r == {"batchItemFailures": [{"itemIdentifier": "m1"}]}, r)
check("hourly upkeep", invoke({"task": "hourly"}).get("ok") is True)
print("Lambda image smoke test passed.")
