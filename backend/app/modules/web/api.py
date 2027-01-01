"""Pages served outside /api: product pages, the sitemap, and (in development) photos."""

from fastapi import APIRouter, Response
from fastapi.responses import HTMLResponse, PlainTextResponse

from app.config import get_settings
from app.core.errors import NotFound
from app.core.storage import get_storage
from app.db import Db
from app.modules.catalog.public import page_data, sitemap
from app.modules.store.public import get_store
from app.modules.web import pages

router = APIRouter(tags=["web"], include_in_schema=False)
_CACHED = {"Cache-Control": "public, max-age=0, s-maxage=60, stale-while-revalidate=86400"}


@router.get("/parts/{slug}", response_class=HTMLResponse)
def part_page(slug: str, db: Db):
    name, part = get_store(db).name, page_data(db, slug)
    if part is None:
        return HTMLResponse(pages.missing_page(name), 404, _CACHED)
    return HTMLResponse(pages.part_page(part, name), headers=_CACHED)


@router.get("/sitemap.xml")
def sitemap_file(db: Db):
    headers = {"Cache-Control": "public, max-age=3600"}
    return Response(pages.sitemap_xml(sitemap(db)), media_type="application/xml", headers=headers)


@router.get("/robots.txt", response_class=PlainTextResponse)
def robots():
    base = get_settings().public_base_url.rstrip("/")
    return PlainTextResponse(
        "User-agent: *\nDisallow: /admin\nDisallow: /order/\nDisallow: /cart\nDisallow: /checkout\n"
        f"Disallow: /api/\nAllow: /api/public/catalog/\nSitemap: {base}/sitemap.xml\n",
        headers={"Cache-Control": "public, max-age=3600"},
    )


@router.get("/media/{key:path}")
def media(key: str):
    """Development only. On AWS, CloudFront reads photos straight from the bucket."""
    s = get_settings()
    if s.storage_backend != "local":
        raise NotFound("Not found.")
    try:
        data = get_storage().get(f"media/{key}")
    except (OSError, ValueError):
        raise NotFound("Not found.") from None
    kind = "image/png" if key.endswith(".png") else "image/jpeg"
    return Response(
        data, media_type=kind, headers={"Cache-Control": "public, max-age=31536000, immutable"}
    )
