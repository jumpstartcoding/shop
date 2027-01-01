"""Sending email from other modules: `Notifier(db).send(template, to, context)`.

`send` only saves a row. The email goes out after the transaction commits, from the worker,
which retries failures. See app/core/queue.py."""

from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.queue import after_commit
from app.modules.notifications.models import OutboxEmail
from app.modules.notifications.templates import BUILT_IN
from app.modules.store.public import get_store


class Notifier:
    def __init__(self, db: Session):
        self.db = db

    def send(
        self,
        template: str,
        to: str,
        context: dict[str, str | None],
        *,
        entity: tuple[str, int] | None = None,
    ) -> None:
        if template not in BUILT_IN:
            raise KeyError(template)
        row = OutboxEmail(
            template=template,
            to_address=to,
            context=context,
            entity_type=entity[0] if entity else None,
            entity_id=entity[1] if entity else None,
        )
        self.db.add(row)
        self.db.flush()
        after_commit(self.db, {"kind": "email", "id": row.id})

    def tell_store(self, title: str, message: str, path: str = "/admin") -> None:
        """Heads-up to the store's own inbox."""
        store = get_store(self.db)
        if store.notify_by_email and store.email:
            link = get_settings().public_base_url.rstrip("/") + path
            self.send(
                "store_notice", store.email, {"title": title, "message": message, "link": link}
            )


__all__ = ["Notifier"]
