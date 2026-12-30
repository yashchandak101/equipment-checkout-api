"""Signatures that follow the Standard Webhooks spec (standardwebhooks.com).

Receivers can check them with an existing library instead of writing their own.
"""

import base64
import hmac

from django.conf import settings
from django.utils import timezone

from .models import WebhookEndpoint

PREFIX = "whsec_"


def endpoint_secret(endpoint: WebhookEndpoint) -> str:
    """The secret shared with one endpoint.

    It's calculated from the server's signing key rather than stored, so a leaked
    database backup doesn't let anyone forge webhooks. Raising the version replaces it.
    """
    identity = f"{endpoint.pk}:{endpoint.secret_version}".encode()
    digest = hmac.digest(settings.WEBHOOK_SIGNING_KEY.encode(), identity, "sha256")
    return PREFIX + base64.b64encode(digest).decode()


def signed_headers(endpoint: WebhookEndpoint, message_id: str, body: bytes) -> dict[str, str]:
    timestamp = str(int(timezone.now().timestamp()))
    key = base64.b64decode(endpoint_secret(endpoint).removeprefix(PREFIX))
    signature = hmac.digest(key, f"{message_id}.{timestamp}.".encode() + body, "sha256")
    return {
        "webhook-id": message_id,
        "webhook-timestamp": timestamp,
        "webhook-signature": "v1," + base64.b64encode(signature).decode(),
    }
