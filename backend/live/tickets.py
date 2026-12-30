"""Lets a browser open a WebSocket.

A browser can't send an Authorization header with one, and an access token in the address
would end up in log files. So the page asks the API for a ticket that only opens a live
connection, and only within 30 seconds.
"""

from django.core import signing

VALID_SECONDS = 30
SALT = "live-ticket"


def issue(company_id: int) -> str:
    return signing.dumps(company_id, salt=SALT)


def company_of(ticket: str) -> int | None:
    try:
        return int(signing.loads(ticket, salt=SALT, max_age=VALID_SECONDS))
    except signing.BadSignature:
        return None
