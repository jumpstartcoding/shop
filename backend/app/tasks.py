"""Operational tasks, runnable from the command line or as Lambda invocations.

uv run python -m app.tasks migrate
uv run python -m app.tasks create-admin --email you@shop.com --name "Your Name"
uv run python -m app.tasks hourly
uv run python -m app.tasks nightly
uv run python -m app.tasks doctor         # go-live checks
uv run python -m app.tasks setup-shop     # starter categories
uv run python -m app.tasks seed-demo      # development only
"""

import argparse
import getpass
import os

import structlog
from sqlalchemy import func, select

from app.config import get_settings
from app.core.security import hash_password
from app.db import get_engine, reset_engine
from app.modules.identity.models import User

log = structlog.get_logger()


def migrate() -> dict:
    from alembic import command

    from app.doctor import alembic_config

    command.upgrade(alembic_config(), "head")
    return {"ok": True, "task": "migrate"}


MIN_PASSWORD = 12


def create_admin(email: str, name: str, password: str) -> dict:
    from email_validator import EmailNotValidError, validate_email
    from sqlalchemy.orm import Session

    name = name.strip()
    try:
        # Same rules as the login form, so the account can actually sign in.
        email = validate_email(email.strip(), check_deliverability=False).normalized
    except EmailNotValidError as exc:
        return {"ok": False, "error": f"Email address: {exc}"}
    if not name:
        return {"ok": False, "error": "Give a name."}
    if len(password) < MIN_PASSWORD:
        return {"ok": False, "error": f"Use a password of at least {MIN_PASSWORD} characters."}

    with Session(get_engine()) as db:
        if db.scalar(select(User).where(func.lower(User.email) == email.lower())):
            return {"ok": False, "error": "A user with that email already exists."}
        user = User(email=email, name=name, password_hash=hash_password(password), role="owner")
        db.add(user)
        db.commit()
        log.info("admin_created", user_id=user.id)
        return {"ok": True, "user_id": user.id}


def hourly() -> dict:
    """Upkeep that catches anything a webhook or queue missed. Each step is its own
    transaction, so one failing can't undo another."""
    from app.container import wire
    from app.db import session_scope
    from app.modules.notifications.delivery import sweep
    from app.modules.orders.lifecycle import expire_unpaid, remind_carts

    wire()
    with session_scope() as db:
        expired = expire_unpaid(db)
    with session_scope() as db:
        reminded = remind_carts(db)
    result = {"ok": True, "orders_expired": expired, "reminders": reminded, "emails_sent": sweep()}
    log.info("hourly_done", **result)
    return result


def nightly() -> dict:
    """Early morning: tell the store what's running low, and delete old technical records."""
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import delete

    from app.container import wire
    from app.core import ratelimit
    from app.db import session_scope
    from app.modules.identity.models import UserSession
    from app.modules.notifications.public import Notifier
    from app.modules.reporting.service import Reports

    wire()
    with session_scope() as db:
        low = Reports(db).reorder()
        if low:
            lines = [f"{r['name']} ({r['sku']}): {r['available']} left" for r in low[:40]]
            more = f"\n...and {len(low) - 40} more." if len(low) > 40 else ""
            Notifier(db).tell_store(
                f"{len(low)} part{'s' if len(low) != 1 else ''} to reorder",
                "These are at or below their reorder point:\n\n" + "\n".join(lines) + more,
                "/admin/reorder",
            )
    with session_scope() as db:
        ratelimit.prune(db)
        db.execute(
            delete(UserSession).where(
                UserSession.expires_at < datetime.now(UTC) - timedelta(days=30)
            )
        )
    result = {"ok": True, "low_stock": len(low)}
    log.info("nightly_done", **result)
    return result


def run(event: dict) -> dict:
    task = event.get("task")
    if task == "migrate":
        return migrate()
    if task == "create_admin":
        return create_admin(event["email"], event["name"], event["password"])
    if task == "nightly":
        return nightly()
    if task == "hourly":
        return hourly()
    if task == "doctor":
        from app.doctor import run_checks

        return run_checks()
    if task == "setup_shop":
        from app.seed import setup_shop

        return setup_shop()
    if task == "load_demo":
        from app.seed import load_demo

        return load_demo()
    if task == "clear_demo":
        from app.seed import clear_demo

        return clear_demo()
    return {"ok": False, "error": f"unknown task {task!r}"}


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.tasks")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate")
    sub.add_parser("nightly")
    sub.add_parser("hourly")
    sub.add_parser("seed-demo")
    sub.add_parser("doctor")
    sub.add_parser("setup-shop")
    ca = sub.add_parser("create-admin")
    ca.add_argument("--email", required=True)
    ca.add_argument("--name", required=True)
    args = parser.parse_args()

    if args.cmd == "migrate":
        print(migrate())
    elif args.cmd == "nightly":
        print(nightly())
    elif args.cmd == "hourly":
        print(hourly())
    elif args.cmd == "create-admin":
        password = os.environ.get("ADMIN_PASSWORD") or getpass.getpass("Password (12+ chars): ")
        print(create_admin(args.email, args.name, password))
    elif args.cmd == "doctor":
        from app.doctor import as_markdown, run_checks

        report = run_checks()
        print(as_markdown(report))
        raise SystemExit(0 if report["ok"] else 1)
    elif args.cmd == "setup-shop":
        from app.seed import setup_shop

        print(setup_shop())
    elif args.cmd == "seed-demo":
        if get_settings().is_production:
            raise SystemExit("Refusing to load demo data into production.")
        from app.seed import seed_demo

        reset_engine()
        print(seed_demo())


if __name__ == "__main__":
    main()
