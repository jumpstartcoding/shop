"""Product pages as real HTML, so search engines and link previews see the part.

The website is one page built by Vite. For /parts/<slug> we take that page's index.html and
fill in the title, description, structured data, and readable content. The app then takes over
in the browser. CloudFront keeps each page for a minute and refreshes it in the background."""

import json
import re
import time
from html import escape
from pathlib import Path

from app.config import get_settings
from app.core.money import dollars

_TITLE = re.compile(r"<title>.*?</title>", re.S)
_DESCRIPTION = re.compile(r'<meta\s+name="description"[^>]*>', re.S)
_ROOT = '<div id="root"></div>'
_FALLBACK = (
    '<!doctype html><html lang="en"><head><meta charset="utf-8"><title></title>'
    '<meta name="description" content=""></head><body><div id="root"></div></body></html>'
)
_cache: tuple[float, str] | None = None


def index_html() -> str:
    """The built website's page, re-read once a minute so a new release is picked up."""
    global _cache
    if _cache and time.monotonic() - _cache[0] < 60:
        return _cache[1]
    s = get_settings()
    if s.site_bucket:
        import boto3

        body = boto3.client("s3", region_name=s.aws_region).get_object(
            Bucket=s.site_bucket, Key="index.html"
        )["Body"]
        html = body.read().decode()
    else:
        path = Path(s.site_dir) / "index.html"
        html = path.read_text() if path.exists() else _FALLBACK
    _cache = (time.monotonic(), html)
    return html


def _fill(html: str, *, title: str, description: str, head: str = "", body: str = "") -> str:
    # Functions, not strings: product text may hold backslashes that re.sub would interpret.
    html = _TITLE.sub(lambda _: f"<title>{escape(title)}</title>", html, count=1)
    meta = f'<meta name="description" content="{escape(description)}">'
    html = _DESCRIPTION.sub(lambda _: meta, html, count=1)
    html = html.replace("</head>", head + "</head>", 1)
    return html.replace(_ROOT, f'<div id="root">{body}</div>', 1)


def _data_script(data: dict) -> str:
    # "<" escaped so product text can never close the script element.
    text = json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")
    return f'<script type="application/ld+json">{text}</script>'


_CONDITIONS = {"new": "New", "used": "Used", "refurbished": "Refurbished"}


def part_page(part: dict, store_name: str) -> str:
    base = get_settings().public_base_url.rstrip("/")
    url = f"{base}/parts/{part['slug']}"
    title = f"{part['name']} | {store_name}"
    bits = [
        _CONDITIONS[part["condition"]] + (f" {part['brand']}" if part["brand"] else ""),
        part["name"],
    ]
    if part["part_number"]:
        bits.append(f"Part no. {part['part_number']}")
    if part["fits_text"]:
        bits.append(f"Fits {part['fits_text']}")
    description = ". ".join(bits)[:300]
    image = base + part["photos"][0]["url"] if part["photos"] else None
    data = {
        "@context": "https://schema.org",
        "@type": "Product",
        "name": part["name"],
        "sku": part["sku"],
        "description": (part["description"] or description)[:5000],
        "offers": {
            "@type": "Offer",
            "url": url,
            "priceCurrency": get_settings().currency.upper(),
            "price": f"{part['price_cents'] / 100:.2f}",
            "availability": "https://schema.org/"
            + ("InStock" if part["available"] else "OutOfStock"),
            "itemCondition": f"https://schema.org/{_CONDITIONS[part['condition']]}Condition",
        },
    }
    if part["part_number"]:
        data["mpn"] = part["part_number"]
    if part["brand"]:
        data["brand"] = {"@type": "Brand", "name": part["brand"]}
    if image:
        data["image"] = [base + p["url"] for p in part["photos"]]
    tags = {"og:type": "product", "og:title": title, "og:description": description, "og:url": url}
    if image:
        tags["og:image"] = image
    head = f'<link rel="canonical" href="{escape(url)}">' + "".join(
        f'<meta property="{k}" content="{escape(v)}">' for k, v in tags.items()
    )
    fits = "".join(
        f"<li>{f['year_from']}-{f['year_to']} {escape(f['make'])} {escape(f['model'])} {escape(f['engine'] or '')}</li>"
        for f in part["fitments"]
    )
    body = (
        f"<main><h1>{escape(part['name'])}</h1><p>{dollars(part['price_cents'])}</p>"
        + (
            f'<img src="{part["photos"][0]["url"]}" alt="{escape(part["name"])}" width="480">'
            if image
            else ""
        )
        + f"<p>{escape(description)}</p><p>{escape(part['description'] or '')}</p>"
        + (f"<h2>Fits these vehicles</h2><ul>{fits}</ul>" if fits else "")
        + "</main>"
    )
    return _fill(
        index_html(),
        title=title,
        description=description,
        head=head + _data_script(data),
        body=body,
    )


def missing_page(store_name: str) -> str:
    return _fill(
        index_html(), title=f"Part not found | {store_name}", description="This part isn't for sale anymore.",
        head='<meta name="robots" content="noindex">',
    )  # fmt: skip


def sitemap_xml(parts: list[tuple[str, str]]) -> str:
    base = get_settings().public_base_url.rstrip("/")
    urls = [
        f"<url><loc>{base}{p}</loc></url>"
        for p in ("/", "/shop", "/about", "/contact", "/policies")
    ]
    urls += [
        f"<url><loc>{base}/parts/{slug}</loc><lastmod>{day}</lastmod></url>" for slug, day in parts
    ]
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{"".join(urls)}</urlset>'
    )
