"""Outgoing email. One function, three backends:

- "ses": Amazon SES (production)
- "file": writes a .eml file to <files_dir>/outbox so you can open it locally
- "disabled": sends nothing

Only the notifications module calls this, from the worker, so a mail outage never affects a
customer's request.
"""

from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formataddr, make_msgid, parseaddr
from pathlib import Path

from app.config import get_settings


class EmailError(Exception):
    pass


@dataclass
class Attachment:
    filename: str
    content: bytes
    mime: str = "application/pdf"


@dataclass
class OutgoingEmail:
    to: str
    subject: str
    text: str
    html: str | None = None
    reply_to: str | None = None
    # One-click unsubscribe target, for marketing mail only.
    unsubscribe_url: str | None = None
    # Display name for the From header (the shop's name) when EMAIL_FROM is a bare address.
    from_name: str | None = None
    attachments: list[Attachment] = field(default_factory=list)


def _build(msg: OutgoingEmail, sender: str) -> EmailMessage:
    m = EmailMessage()
    m["From"] = sender
    m["To"] = msg.to
    m["Subject"] = msg.subject
    m["Message-ID"] = make_msgid(domain=parseaddr(sender)[1].rpartition("@")[2] or "localhost")
    if msg.reply_to:
        m["Reply-To"] = msg.reply_to
    if msg.unsubscribe_url:
        m["List-Unsubscribe"] = f"<{msg.unsubscribe_url}>"
        m["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    m.set_content(msg.text)
    if msg.html:
        m.add_alternative(msg.html, subtype="html")
    for a in msg.attachments:
        maintype, subtype = a.mime.split("/", 1)
        m.add_attachment(a.content, maintype=maintype, subtype=subtype, filename=a.filename)
    return m


def sender_for(email_from: str, from_name: str | None) -> str:
    name, address = parseaddr(email_from)
    if name or not from_name or not address:
        return email_from
    clean = " ".join(from_name.replace('"', "").split())[:70]
    return formataddr((clean, address))


def send_email(msg: OutgoingEmail) -> str | None:
    """Send and return a provider message id. Raises EmailError on failure."""
    s = get_settings()
    if "\n" in msg.to or "\r" in msg.to or "\n" in msg.subject or "\r" in msg.subject:
        raise EmailError("Invalid address or subject.")
    built = _build(msg, sender_for(s.email_from, msg.from_name))
    if s.demo and s.is_production:
        return None  # kept in the outbox for staff to open; never sent
    if s.email_backend == "disabled":
        return None
    if s.email_backend == "file":
        outbox = Path(s.files_dir) / "outbox"
        outbox.mkdir(parents=True, exist_ok=True)
        mid = built["Message-ID"].strip("<>").split("@")[0]
        (outbox / f"{mid}.eml").write_bytes(built.as_bytes())
        return mid
    if s.email_backend == "ses":
        try:
            import boto3

            client = boto3.client("sesv2", region_name=s.aws_region)
            resp = client.send_email(
                FromEmailAddress=str(built["From"]),
                Destination={"ToAddresses": [msg.to]},
                Content={"Raw": {"Data": built.as_bytes()}},
            )
            return resp.get("MessageId")
        except Exception as exc:  # network, throttling, sandbox restrictions
            raise EmailError(str(exc)) from exc
    raise EmailError(f"Unknown EMAIL_BACKEND {s.email_backend!r}")
