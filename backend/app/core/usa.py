"""US states the store can ship to or collect tax for."""

from typing import Annotated

from pydantic import AfterValidator, BeforeValidator

STATES = (
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH "
    "NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY"
).split()
REMOTE = frozenset({"AK", "HI"})


def _check(v: str) -> str:
    if v not in STATES:
        raise ValueError("Choose a US state.")
    return v


State = Annotated[
    str,
    BeforeValidator(lambda v: v.strip().upper() if isinstance(v, str) else v),
    AfterValidator(_check),
]
