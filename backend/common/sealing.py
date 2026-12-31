"""Encrypts the few secrets that we have to read again, such as a company's payment keys.

Passwords and API keys only need to be compared, so those are hashed instead.

`SECRETS_KEYS` holds one or more keys, separated by commas. The first one seals, and all of them
open. To replace a key, put the new one in front, and drop the old one once everything has been
sealed again.
"""

from cryptography.fernet import Fernet, MultiFernet
from django.conf import settings


def _box() -> MultiFernet:
    return MultiFernet([Fernet(key) for key in settings.SECRETS_KEYS])


def seal(secret: str) -> str:
    return _box().encrypt(secret.encode()).decode()


def unseal(sealed: str) -> str:
    return _box().decrypt(sealed.encode()).decode()
