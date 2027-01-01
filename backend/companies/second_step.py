"""The second step at sign-in: a code from an app, which changes every 30 seconds.

That's RFC 6238, which every authenticator app knows. Both sides have the same secret, and count
how many half minutes have passed since 1970. So nothing has to be sent.
"""

import base64
import hmac
import secrets
import time
from urllib.parse import quote, urlencode

from django.utils.crypto import salted_hmac

from common.sealing import unseal

from .models import Login

STEP_SECONDS = 30
# Clocks are never exactly the same, and nobody types six digits at once.
STEPS_APART = 1
# No letters and digits that look alike, because people write these down.
LETTERS = "23456789ABCDEFGHJKMNPQRSTVWXYZ"
RECOVERY_CODES = 10


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode()


def link_for(email: str, secret: str) -> str:
    """What the app reads from the QR code."""
    query = urlencode({"secret": secret, "issuer": "Kitroom"})
    return f"otpauth://totp/{quote(f'Kitroom:{email}')}?{query}"


def code_at(secret: str, step: int) -> str:
    digest = hmac.digest(base64.b32decode(secret), step.to_bytes(8), "sha1")
    start = digest[-1] & 0x0F
    number = int.from_bytes(digest[start : start + 4]) & 0x7FFFFFFF
    return f"{number % 1_000_000:06}"


def is_right(login: Login, code: str) -> bool:
    """True once for each code. Whoever looked over someone's shoulder can't use it again."""
    typed = "".join(code.split())
    now = int(time.time()) // STEP_SECONDS
    secret = unseal(login.totp_secret)
    for step in range(now - STEPS_APART, now + STEPS_APART + 1):
        if hmac.compare_digest(code_at(secret, step).encode(), typed.encode()):
            unused = Login.objects.filter(pk=login.pk, totp_last_step__lt=step)
            return bool(unused.update(totp_last_step=step))
    return False


def new_recovery_codes() -> list[str]:
    """For a phone that fell into a river. Each one works once."""
    return ["-".join(random_letters(4) for _ in range(3)) for _ in range(RECOVERY_CODES)]


def random_letters(count: int) -> str:
    return "".join(secrets.choice(LETTERS) for _ in range(count))


def fingerprint(recovery_code: str) -> str:
    """With our own key in it, so that a stolen backup isn't enough to try them all."""
    clean = "".join(letter for letter in recovery_code.upper() if letter in LETTERS)
    return salted_hmac("companies.recovery-code", clean, algorithm="sha256").hexdigest()
