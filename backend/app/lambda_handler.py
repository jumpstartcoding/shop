"""AWS Lambda entry point.

HTTP requests (from the Function URL behind CloudFront) go to FastAPI through Mangum.
The worker function runs the same image and handler, fed by the SQS queue.
Operational tasks are direct invocations with a JSON payload:

    {"task": "migrate"}                                   run Alembic migrations to head
    {"task": "doctor"}                                    go-live checks (see app/doctor.py)
    {"task": "setup_shop"}                                starter categories
    {"task": "load_demo"}, {"task": "clear_demo"}         sample store for a demo (demo mode only)
    {"task": "create_admin", "email": ..., "name": ...,   create the owner account
     "password": ...}
    {"task": "hourly"}, {"task": "nightly"}               upkeep (scheduled)

Secrets are read from Parameter Store (SSM_PREFIX, e.g. /shop/prod) once per cold start,
before any settings are built.
"""

import json
import os

if os.environ.get("SSM_PREFIX"):
    from app.core.ssm import load_parameters

    load_parameters(os.environ["SSM_PREFIX"])

import structlog  # noqa: E402
from mangum import Mangum  # noqa: E402

from app.core.queue import handle  # noqa: E402
from app.main import app  # noqa: E402

_http = Mangum(app, lifespan="off")
log = structlog.get_logger()


def _queue(event: dict) -> dict:
    """Handle each queued message on its own. Only the failed ones go back to the queue; after
    a few tries SQS moves them to the dead-letter queue, which raises an alarm."""
    failed = []
    for record in event["Records"]:
        try:
            handle(json.loads(record["body"]))
        except Exception:
            log.exception("queue_message_failed", message_id=record["messageId"])
            failed.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failed}


def handler(event, context):
    if isinstance(event, dict) and "task" in event:
        from app import tasks

        return tasks.run(event)
    if (
        isinstance(event, dict)
        and (event.get("Records") or [{}])[0].get("eventSource") == "aws:sqs"
    ):
        return _queue(event)
    return _http(event, context)
