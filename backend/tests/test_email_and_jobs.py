import json

import pytest
from sqlalchemy import select, text

from app.core import queue
from app.core.email import EmailError
from app.db import session_scope
from app.modules.notifications import delivery
from app.modules.notifications.models import OutboxEmail
from app.modules.notifications.public import Notifier
from app.modules.notifications.templates import BUILT_IN, fill, to_html


def send(**ctx):
    with session_scope() as db:
        Notifier(db).send(
            "refund_issued", "jo@example.com", {"first_name": "Jo", "amount": "$5"} | ctx
        )


def rows():
    with session_scope() as db:
        return [
            (e.status, e.attempts) for e in db.scalars(select(OutboxEmail).order_by(OutboxEmail.id))
        ]


def test_email_goes_out_after_commit(outbox):
    send()
    assert rows() == [("sent", 1)] and len(outbox()) == 1


def test_no_email_when_the_change_is_undone(outbox):
    with pytest.raises(RuntimeError), session_scope() as db:
        Notifier(db).send("refund_issued", "jo@example.com", {})
        raise RuntimeError
    assert outbox() == [] and rows() == []


def test_email_waits_for_the_outer_commit(outbox):
    with session_scope() as db:
        Notifier(db).send("refund_issued", "jo@example.com", {})
        with db.begin_nested():
            db.execute(text("SELECT 1"))
        assert outbox() == []
    assert len(outbox()) == 1


def test_failure_is_kept_and_swept_up(monkeypatch, outbox):
    real = delivery.send_email

    def down(_):
        raise EmailError("SES is down")

    monkeypatch.setattr(delivery, "send_email", down)
    send()
    assert rows() == [("pending", 1)]
    monkeypatch.setattr(delivery, "send_email", real)
    assert delivery.sweep() == 0  # too soon; the queue is still retrying
    with session_scope() as db:
        db.execute(text("UPDATE email_outbox SET created_at = now() - interval '1 hour'"))
    assert delivery.sweep() == 1
    assert rows() == [("sent", 2)] and len(outbox()) == 1


def test_gives_up_eventually(monkeypatch, owner):
    def down(_):
        raise EmailError("bad address")

    monkeypatch.setattr(delivery, "send_email", down)
    send()
    for _ in range(delivery.MAX_ATTEMPTS):
        delivery.deliver(1)
    assert rows() == [("failed", delivery.MAX_ATTEMPTS)]
    assert owner.post("/api/emails/1/retry").status_code == 204


def test_worker_returns_only_failed_messages(monkeypatch):
    from app.lambda_handler import handler

    seen = []

    def work(m):
        seen.append(m["id"])
        if m["id"] == 2:
            raise RuntimeError

    monkeypatch.setitem(queue._handlers, "email", work)
    record = lambda n: {
        "messageId": f"m{n}",
        "eventSource": "aws:sqs",
        "body": json.dumps({"kind": "email", "id": n}),
    }  # noqa: E731
    out = handler({"Records": [record(1), record(2), record(3)]}, None)
    assert seen == [1, 2, 3] and out == {"batchItemFailures": [{"itemIdentifier": "m2"}]}


def test_scheduled_tasks(make_part, outbox):
    from app.lambda_handler import handler

    make_part(name="Low part", stock=1, reorder_at=2)
    assert handler({"task": "hourly"}, None)["ok"]
    assert handler({"task": "nightly"}, None)["low_stock"] == 1
    assert "1 part to reorder" in outbox("store@example.com")[-1]["Subject"]


def test_wording_can_be_edited_and_reset(owner, outbox):
    url = "/api/email-templates/refund_issued"
    assert (
        owner.put(
            url, json={"subject": "Money back!", "body": "Hey {first_name}, {amount} {unknown}"}
        ).status_code
        == 204
    )
    send()
    assert outbox()[0]["Subject"] == "Money back!"
    assert "Hey Jo, $5 {unknown}" in outbox()[0].get_body(("plain",)).get_content()
    owner.delete(url)
    send()
    assert outbox()[1]["Subject"] != "Money back!"
    assert (
        owner.put(
            "/api/email-templates/staff_invite", json={"subject": "x", "body": "y"}
        ).status_code
        == 404
    )


def test_templates_are_complete():
    for key, t in BUILT_IN.items():
        assert "{" not in fill(t.subject + t.body, {}), key


def test_html_is_escaped():
    html = to_html("Hi <b>\n\nhttps://x.test/a", "A&B", "Open", "https://x.test/a")
    assert "&lt;b&gt;" in html and "A&amp;B" in html and ">Open</a>" in html


def test_doctor():
    from app.doctor import as_markdown, run_checks

    report = run_checks()
    assert report["ok"], as_markdown(report)
    assert {c["id"] for c in report["checks"]} >= {"shipping", "jobs", "store", "stripe"}


def test_setup_and_demo():
    from app.tasks import create_admin, run

    assert run({"task": "setup_shop"})["categories_added"] == 14
    assert run({"task": "setup_shop"})["categories_added"] == 0
    assert create_admin("boss@example.com", "Boss", "long-enough-pass")["ok"]
    assert not create_admin("boss@example.com", "Boss", "long-enough-pass")["ok"]
