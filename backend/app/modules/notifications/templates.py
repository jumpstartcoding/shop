"""Built-in email wording and the plain-text to HTML layout. Adding an email type means
adding an entry here; nothing else changes."""

import re
from dataclasses import dataclass
from html import escape


@dataclass(frozen=True)
class Template:
    label: str
    subject: str
    body: str
    button: str | None = None  # text of the button that opens {link}
    editable: bool = True


BUILT_IN: dict[str, Template] = {
    "order_confirmed": Template(
        "Order confirmation",
        "We got your order {order_number}",
        "Hi {first_name},\n\nThank you for your order. We're getting it ready now.\n\n{items}\n\n"
        "{totals}\n\n{delivery}\n\nFollow your order here:\n{link}\n\nDoes a part look wrong "
        "for your vehicle? Reply to this email before it ships and we'll fix it.\n\n{store_name}",
        "View your order",
    ),
    "order_shipped": Template(
        "Order shipped",
        "Your order {order_number} is on its way",
        "Hi {first_name},\n\nYour order has shipped with {carrier}.\nTracking number: {tracking}"
        "\n\nFollow your order here:\n{link}\n\n{store_name}",
        "Track your package",
    ),
    "order_ready": Template(
        "Ready for pickup",
        "Your order {order_number} is ready to pick up",
        "Hi {first_name},\n\nYour order is packed and waiting for you.\n\n{pickup}\n\nBring your "
        "order number or this email:\n{link}\n\n{store_name}",
        "View your order",
    ),
    "order_cancelled": Template(
        "Order cancelled",
        "Your order {order_number} was cancelled",
        "Hi {first_name},\n\nYour order {order_number} has been cancelled.\n{refund_note}\n\n"
        "Questions? Reply to this email.\n\n{store_name}",
    ),
    "refund_issued": Template(
        "Refund sent",
        "Your refund for order {order_number}",
        "Hi {first_name},\n\nWe've refunded {amount} to your original payment method. Banks "
        "usually take 5 to 10 business days to show it.\n\n{link}\n\n{store_name}",
        "View your order",
    ),
    "return_approved": Template(
        "Return approved",
        "Your return for order {order_number} is approved",
        "Hi {first_name},\n\nYour return {return_number} is approved. Pack the items well and "
        "write {return_number} on the outside of the box.\n\n{instructions}\n\nWe'll refund you "
        "once we've checked the items.\n\n{link}\n\n{store_name}",
        "View your order",
    ),
    "return_rejected": Template(
        "Return declined",
        "About your return for order {order_number}",
        "Hi {first_name},\n\nWe can't accept return {return_number}.\n\n{instructions}\n\n"
        "Questions? Reply to this email.\n\n{store_name}",
    ),
    "find_orders": Template(
        "Order links",
        "Your orders with {store_name}",
        "Hi,\n\nYou asked for links to your recent orders:\n\n{items}\n\nIf you didn't ask for "
        "this, you can ignore it.\n\n{store_name}",
    ),
    "cart_reminder": Template(
        "Unfinished order reminder",
        "Still need these parts?",
        "Hi {first_name},\n\nYou left these in your cart:\n\n{items}\n\nWe aren't holding them, "
        "so check they're still in stock:\n{link}\n\n{store_name}\n{store_address}\n\n"
        "Don't want reminders? Unsubscribe: {unsubscribe}",
        "Back to my cart",
    ),
    "staff_invite": Template(
        "Staff invitation",
        "You've been added to {store_name}",
        "Hi {first_name},\n\nYou have a staff account for {store_name}. Choose a password to "
        "get started. This link works once and expires in 3 days.\n\n{link}\n\n{store_name}",
        "Choose a password",
        editable=False,
    ),
    "password_reset": Template(
        "Password reset",
        "Reset your {store_name} password",
        "Hi {first_name},\n\nUse this link to choose a new password. It works once and expires "
        "in 2 hours. If you didn't ask for it, ignore this email.\n\n{link}\n\n{store_name}",
        "Choose a new password",
        editable=False,
    ),
    "store_notice": Template(
        "Notice to the store",
        "{title}",
        "{message}\n\n{link}",
        "Open the dashboard",
        editable=False,
    ),
}

PLACEHOLDERS = {
    "first_name", "store_name", "store_phone", "store_address", "order_number", "items", "totals",
    "delivery", "link", "carrier", "tracking", "pickup", "refund_note", "amount", "return_number",
    "instructions", "unsubscribe", "title", "message",
}  # fmt: skip
_TOKEN = re.compile(r"\{([a-z_]+)\}")
_URL = re.compile(r"https?://[^\s<]+")


def fill(text: str, ctx: dict[str, str | None]) -> str:
    """Replace known {placeholders}; leave anything else exactly as written."""
    filled = _TOKEN.sub(lambda m: str(ctx.get(m[1]) or "") if m[1] in PLACEHOLDERS else m[0], text)
    return re.sub(r"\n{3,}", "\n\n", filled).strip()


def to_html(text: str, store_name: str, button: str | None, link: str | None) -> str:
    """One column, system fonts, inline styles: what mail apps reliably show."""
    blocks = []
    for para in text.split("\n\n"):
        if button and link and link in para:
            lead = para.replace(link, "").strip()
            if lead:
                blocks.append(f'<p style="margin:0 0 12px">{escape(lead)}</p>')
            blocks.append(
                f'<p style="margin:0 0 20px"><a href="{escape(link)}" style="display:inline-block;'
                "background:#14191c;color:#fff;text-decoration:none;font-weight:600;"
                f'padding:12px 22px;border-radius:6px">{escape(button)}</a></p>'
            )
            continue
        safe = _URL.sub(
            lambda m: f'<a href="{m[0]}" style="color:#1d5b8f">{m[0]}</a>', escape(para)
        )
        blocks.append(f'<p style="margin:0 0 16px">{safe.replace(chr(10), "<br>")}</p>')
    return (
        '<!doctype html><html><body style="margin:0;background:#f4f3f1;padding:24px 12px">'
        '<div style="max-width:560px;margin:0 auto;background:#fff;border-radius:10px;'
        "padding:28px;font:16px/1.5 -apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;"
        'color:#17181a">'
        f'<p style="margin:0 0 24px;font-size:20px;font-weight:700">{escape(store_name)}</p>'
        f"{''.join(blocks)}</div></body></html>"
    )
