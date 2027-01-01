"""Background work that must happen only if the transaction commits.

`after_commit(db, message)` buffers a message on the session. When (and only when) the
session commits, the message goes to the queue:

- "sqs":    Amazon SQS, handled by the worker Lambda, retried and dead-lettered by AWS
- "inline": handled right away in this process (development and tests)

Losing a message here is safe: the work is also a row in the database, and the hourly sweep
picks up rows that were never handled.
"""

import json
from collections.abc import Callable
from functools import lru_cache
from typing import Protocol

import structlog
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.config import get_settings

log = structlog.get_logger()
_KEY = "after_commit_messages"


class Queue(Protocol):
    def publish(self, message: dict) -> None: ...


class InlineQueue:
    def publish(self, message: dict) -> None:
        handle(message)


class SqsQueue:
    def __init__(self, url: str, region: str):
        import boto3

        self.url = url
        self.client = boto3.client("sqs", region_name=region)

    def publish(self, message: dict) -> None:
        self.client.send_message(QueueUrl=self.url, MessageBody=json.dumps(message))


@lru_cache
def get_queue() -> Queue:
    s = get_settings()
    return SqsQueue(s.job_queue_url, s.aws_region) if s.job_queue_url else InlineQueue()


_handlers: dict[str, Callable[[dict], None]] = {}


def register(kind: str, handler: Callable[[dict], None]) -> None:
    _handlers[kind] = handler


def handle(message: dict) -> None:
    handler = _handlers.get(message.get("kind", ""))
    if handler is None:
        raise ValueError(f"no handler for message kind {message.get('kind')!r}")
    handler(message)


def after_commit(db: Session, message: dict) -> None:
    db.info.setdefault(_KEY, []).append(message)


@event.listens_for(Session, "after_commit")
def _flush(session: Session) -> None:
    if session.in_nested_transaction():  # a savepoint; the real commit is still to come
        return
    for message in session.info.pop(_KEY, []):
        try:
            get_queue().publish(message)
        except Exception:  # the sweep retries it; the customer's request already succeeded
            log.exception("queue_publish_failed", message=message)


@event.listens_for(Session, "after_rollback")
def _discard(session: Session) -> None:
    if session.in_nested_transaction():
        return
    session.info.pop(_KEY, None)
