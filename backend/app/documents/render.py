"""Server-side PDFs with WeasyPrint (HTML + CSS -> PDF). No browser screenshots.

Fonts are bundled (Barlow, SIL OFL) so documents look the same on a laptop and on Lambda.
"""

import base64
import logging
import sys
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import structlog
from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.core.errors import AppError
from app.core.money import dollars
from app.core.storage import get_storage

HERE = Path(__file__).parent
log = structlog.get_logger()
# WeasyPrint warns about its font-subsetting fallback on every render; it isn't actionable.
logging.getLogger("weasyprint").setLevel(logging.ERROR)
logging.getLogger("fontTools").setLevel(logging.ERROR)


@lru_cache
def _env() -> Environment:
    env = Environment(
        loader=FileSystemLoader(HERE / "templates"),
        autoescape=select_autoescape(["html"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters.update(
        money=dollars,
        date=lambda value, tz: (
            value.astimezone(ZoneInfo(tz)).strftime("%b %-d, %Y") if value else ""
        ),
    )
    return env


def _logo(key: str | None) -> str | None:
    if not key:
        return None
    try:
        return f"data:image/png;base64,{base64.b64encode(get_storage().get(key)).decode()}"
    except Exception:  # a missing logo must never block a document
        log.warning("logo_missing", key=key)
        return None


def _weasyprint_html():
    """WeasyPrint loads Pango and GObject from the operating system when first imported. If
    they're missing, fail with a message that says what to install instead of a bare 500."""
    try:
        from weasyprint import HTML
    except OSError as exc:
        if sys.platform == "darwin":
            fix = (
                "On a Mac: run `brew install pango`, then start the server with "
                "`export DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib` set in the same terminal."
            )
        else:
            fix = "On Debian/Ubuntu: `apt install libpango-1.0-0 libpangoft2-1.0-0`."
        log.error("pdf_engine_unavailable", error=str(exc))
        raise AppError(
            "PDFs can't be made on this computer because WeasyPrint's text libraries "
            f"(Pango) weren't found. {fix}",
            status_code=503,
            code="pdf_unavailable",
        ) from exc
    return HTML


def render_pdf(template: str, *, logo_key: str | None, **context) -> bytes:
    HTML = _weasyprint_html()  # noqa: N806
    html = _env().get_template(template).render(logo=_logo(logo_key), **context)
    return HTML(string=html, base_url=str(HERE / "templates") + "/").write_pdf()
