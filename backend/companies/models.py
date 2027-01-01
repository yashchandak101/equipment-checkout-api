import hashlib
import secrets
from datetime import timedelta
from typing import Self

from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser
from django.contrib.postgres.fields import ArrayField
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.timezone import now

from .roles import Can


class Company(models.Model):
    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=60, unique=True)
    timezone = models.CharField(max_length=64, default="Asia/Kolkata")
    # The company's own lending rules, see core/services.py.
    items_per_person = models.PositiveSmallIntegerField(
        default=5,
        validators=[MinValueValidator(1), MaxValueValidator(100)],
        help_text="How many items one person can have at the same time.",
    )
    longest_loan_days = models.PositiveSmallIntegerField(
        default=30,
        validators=[MinValueValidator(1), MaxValueValidator(365)],
        help_text="For how long an item can be taken or booked.",
    )
    monthly_report = models.BooleanField(
        default=False,
        db_default=False,
        help_text="On the first of the month, managers get an email about the last one.",
    )
    predicts_late = models.BooleanField(
        default=False,
        db_default=False,
        help_text="Managers see who will probably bring something back late, and why.",
    )
    uses_assistant = models.BooleanField(
        default=False,
        db_default=False,
        help_text="People can ask questions, and a language model answers them.",
    )
    # Only demo companies have this.
    erase_after = models.DateTimeField(null=True, blank=True, db_index=True, editable=False)
    created_at = models.DateTimeField(default=now, editable=False)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "companies"

    def __str__(self) -> str:
        return self.name


class CompanyOwned(models.Model):
    """A record that belongs to one company. Its table needs `protect()` in a migration."""

    company = models.ForeignKey(
        Company, on_delete=models.PROTECT, related_name="+", db_index=False, editable=False
    )

    class Meta:
        abstract = True


def digest(secret: str) -> str:
    """These secrets are long and random, so a fast hash is enough. Passwords need a slow one."""
    return hashlib.sha256(secret.encode()).hexdigest()


class Login(models.Model):
    """How someone signs in, next to what Django's own user has. It belongs to the person, and not
    to one of their companies."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, primary_key=True, related_name="login"
    )
    # Every token has this number in it. When it goes up, all tokens from before stop working.
    generation = models.PositiveIntegerField(default=0)
    email_confirmed_at = models.DateTimeField(null=True)
    # For the second step at sign-in, sealed with common/sealing.py. It counts from `totp_since` on.
    totp_secret = models.TextField(blank=True)
    totp_since = models.DateTimeField(null=True)
    # The newest code that was used, so that none works twice.
    totp_last_step = models.PositiveBigIntegerField(default=0)
    # Since the last right one.
    wrong_codes = models.PositiveSmallIntegerField(default=0)
    # Only fingerprints of them, and only the ones that weren't used yet.
    recovery_codes = ArrayField(models.CharField(max_length=64), default=list)

    def __str__(self) -> str:
        return f"Login of user #{self.pk}"

    @property
    def has_second_step(self) -> bool:
        return self.totp_since is not None


def generation_of(user: AbstractBaseUser) -> int:
    """What a token has to say to still work. Most people never got past the first one."""
    login: Login | None = getattr(user, "login", None)
    return login.generation if login else 0


class Invitation(CompanyOwned):
    """A link that lets someone sign in to a company. Only a hash of it is stored."""

    VALID_FOR = timedelta(days=7)

    employee = models.ForeignKey(
        "core.Employee", on_delete=models.CASCADE, related_name="invitations", db_constraint=False
    )
    token_hash = models.CharField(max_length=64, unique=True, editable=False)
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=now, editable=False)

    class Meta:
        ordering = ["-id"]

    def __str__(self) -> str:
        return f"Invitation #{self.pk}"


class ApiKey(CompanyOwned):
    """Lets another program use the API as the person who made the key."""

    PREFIX = "kr_"

    created_by = models.ForeignKey(
        "core.Employee", on_delete=models.CASCADE, related_name="api_keys", db_constraint=False
    )
    name = models.CharField(max_length=60)
    # The start of the key, so people can tell their keys apart.
    shown_as = models.CharField(max_length=16, editable=False)
    key_hash = models.CharField(max_length=64, unique=True, editable=False)
    permissions = ArrayField(
        models.CharField(max_length=32, choices=Can.choices), default=list, blank=True
    )
    created_at = models.DateTimeField(default=now, editable=False)
    last_used_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-id"]
        indexes = [models.Index(fields=["company", "-id"], name="api_key_newest")]

    def __str__(self) -> str:
        return f"{self.name} ({self.shown_as}…)"

    @classmethod
    def generate(cls, **fields: object) -> tuple[Self, str]:
        """Returns the record and the key itself, which can't be shown again."""
        key = cls.PREFIX + secrets.token_urlsafe(32)
        return cls.objects.create(shown_as=key[:9], key_hash=digest(key), **fields), key
