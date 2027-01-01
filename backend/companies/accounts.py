"""What people do with their own account: a new password, a second step, and signing out.

An account belongs to a person. They can be at several companies with it.
"""

from datetime import timedelta

from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core import signing
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

from common.mail import deliver
from common.sealing import seal

from . import exceptions, second_step
from .models import Company, Login
from .roles import Role

CONFIRM_WITHIN = timedelta(days=7)
# Only someone who knows the password gets to try codes. After this many wrong ones in a row, the
# password isn't a secret any more, and a new one is what helps.
MOST_WRONG_CODES = 10
NEW_PASSWORD = f"{settings.WEB_URL}/forgot-password"
IF_IT_WAS_NOT_YOU = f"If that wasn't you, choose a new password:\n{NEW_PASSWORD}"

# The token holds a fingerprint of the password, so it stops working once there's a new one.
reset_tokens = PasswordResetTokenGenerator()


def login_of(user: User) -> Login:
    return Login.objects.get_or_create(user=user)[0]


def tell(user: User, subject: str, *paragraphs: str) -> None:
    """Writes to someone about their account, once what it's about is saved."""
    transaction.on_commit(lambda: deliver(user.email, subject, *paragraphs))


# --- Signing in -----------------------------------------------------------------------------


def check_sign_in(email: str, password: str, code: str) -> User:
    user = authenticate(username=email, password=password)
    if not isinstance(user, User):
        raise exceptions.WrongCredentials()
    login = login_of(user)
    if login.has_second_step:
        if not code:
            raise exceptions.CodeNeeded()
        check_code(user, login, code)
    return user


def check_code(user: User, login: Login, code: str) -> None:
    """Counts a try before it looks at the code. Otherwise a hundred tries at the same moment
    would all be the first one."""
    mine = Login.objects.filter(pk=login.pk)
    if not mine.filter(wrong_codes__lt=MOST_WRONG_CODES).update(wrong_codes=F("wrong_codes") + 1):
        raise exceptions.TooManyWrongCodes()
    if second_step.is_right(login, code) or use_recovery_code(user, code):
        mine.update(wrong_codes=0)
        return
    if mine.filter(wrong_codes=MOST_WRONG_CODES).exists():
        tell(
            user,
            "Someone knows your password",
            f"They typed it, and then {MOST_WRONG_CODES} wrong codes. Nobody got in, and nobody"
            " can sign in to your account with this password any more.",
            f"Choose a new one:\n{NEW_PASSWORD}",
        )
    raise exceptions.WrongCode()


@transaction.atomic
def use_recovery_code(user: User, code: str) -> bool:
    login = Login.objects.select_for_update().get(user=user)
    used = second_step.fingerprint(code)
    if used not in login.recovery_codes:
        return False
    login.recovery_codes.remove(used)
    login.save(update_fields=["recovery_codes"])
    tell(
        user,
        "A recovery code was used",
        "Someone signed in to your account with one of your recovery codes. You have"
        f" {len(login.recovery_codes)} left.",
        IF_IT_WAS_NOT_YOU,
    )
    return True


def sign_out_everywhere(user: User) -> None:
    """Every token has the number of its generation in it, and now there's a new one."""
    Login.objects.filter(pk=login_of(user).pk).update(generation=F("generation") + 1)
    user.refresh_from_db()


# --- Passwords ------------------------------------------------------------------------------


def send_reset_link(email: str) -> None:
    """Tells nobody whether there's such an account, except for its owner."""
    user = User.objects.filter(username=email, is_active=True).first()
    if user is None or not user.has_usable_password():
        return
    token = f"{urlsafe_base64_encode(str(user.pk).encode())}.{reset_tokens.make_token(user)}"
    tell(
        user,
        "Choose a new password",
        "Someone asked for a new password for your account. If that was you, choose one here"
        f" within an hour:\n{settings.WEB_URL}/reset-password?token={token}",
        "If it wasn't you, do nothing. Your old password still works.",
    )


@transaction.atomic
def reset_password(token: str, password: str) -> None:
    """It doesn't sign anyone in. Whoever has a second step still needs it, because an email
    account is easier to get into than a phone."""
    encoded, _, secret = token.partition(".")
    try:
        user_id = int(urlsafe_base64_decode(encoded))
    except ValueError as error:
        raise exceptions.ResetLinkNotValid() from error
    user = User.objects.select_for_update().filter(pk=user_id, is_active=True).first()
    if user is None or not reset_tokens.check_token(user, secret):
        raise exceptions.ResetLinkNotValid()
    set_password(user, password)
    mark_confirmed(user)


@transaction.atomic
def change_password(user: User, current: str, password: str) -> None:
    check_password(user, current)
    set_password(user, password)


def check_password(user: User, password: str) -> None:
    if not user.has_usable_password():
        raise exceptions.NoPassword()
    if not user.check_password(password):
        raise exceptions.WrongPassword()


def set_password(user: User, password: str) -> None:
    """Also signs out everyone who's in. One of them may be the reason for the new password."""
    user.set_password(password)
    user.save(update_fields=["password"])
    sign_out_everywhere(user)
    Login.objects.filter(user=user).update(wrong_codes=0)
    tell(
        user,
        "Your password was changed",
        "Your account has a new password. Everyone who was signed in with the old one is signed"
        " out.",
        IF_IT_WAS_NOT_YOU,
    )


# --- The second step ------------------------------------------------------------------------


def start_second_step(user: User) -> tuple[str, str]:
    """A secret for the app. It only counts once a code proves that the app has it."""
    login = login_of(user)
    if not user.has_usable_password():
        raise exceptions.NoPassword()
    if has_to_confirm(user):
        # Otherwise someone could sign up with your email, and lock you out for good.
        raise exceptions.ConfirmEmailFirst()
    if login.has_second_step:
        raise exceptions.SecondStepIsOn()
    secret = second_step.new_secret()
    Login.objects.filter(pk=login.pk, totp_since=None).update(totp_secret=seal(secret))
    return secret, second_step.link_for(user.email, secret)


@transaction.atomic
def confirm_second_step(user: User, code: str) -> list[str]:
    login = Login.objects.select_for_update().get(pk=login_of(user).pk)
    if login.has_second_step:
        raise exceptions.SecondStepIsOn()
    if not login.totp_secret or not second_step.is_right(login, code):
        raise exceptions.WrongCode()
    codes = second_step.new_recovery_codes()
    login.totp_since = timezone.now()
    login.recovery_codes = [second_step.fingerprint(one) for one in codes]
    login.save(update_fields=["totp_since", "recovery_codes"])
    tell(
        user,
        "Signing in needs a code now",
        "From now on, you need your password and a code from your authenticator app. Keep your"
        " recovery codes somewhere safe, for when you lose your phone.",
        IF_IT_WAS_NOT_YOU,
    )
    return codes


def stop_second_step(user: User, password: str) -> None:
    check_password(user, password)
    forget_second_step(user)


def forget_second_step(user: User) -> None:
    Login.objects.filter(user=user).update(
        totp_secret="", totp_since=None, recovery_codes=[], wrong_codes=0
    )
    tell(
        user,
        "Signing in doesn't need a code any more",
        "The second step is off, so your password is enough to sign in.",
        IF_IT_WAS_NOT_YOU,
    )


# --- Is it really their email? --------------------------------------------------------------


def send_confirmation(user: User) -> None:
    token = signing.dumps([user.pk, user.email], salt="companies.confirm-email")
    tell(
        user,
        "Is this your email?",
        "Someone signed up at Kitroom with it. If that was you, confirm it here within 7 days:"
        f"\n{settings.WEB_URL}/confirm-email?token={token}",
        "If it wasn't you, do nothing.",
    )


def confirm_email(token: str) -> None:
    try:
        user_id, email = signing.loads(
            token, salt="companies.confirm-email", max_age=CONFIRM_WITHIN
        )
    except signing.BadSignature as error:
        raise exceptions.ConfirmLinkNotValid() from error
    user = User.objects.filter(pk=user_id, email=email).first()
    if user is None:
        raise exceptions.ConfirmLinkNotValid()
    mark_confirmed(user)


def mark_confirmed(user: User) -> None:
    Login.objects.filter(pk=login_of(user).pk, email_confirmed_at=None).update(
        email_confirmed_at=timezone.now()
    )


def has_to_confirm(user: User) -> bool:
    login: Login | None = getattr(user, "login", None)
    is_confirmed = login is not None and login.email_confirmed_at is not None
    return settings.CONFIRM_EMAILS and user.has_usable_password() and not is_confirmed


def may_send_emails(company: Company) -> bool:
    """Anyone can sign up, or open a demo. That mustn't become a way to email strangers."""
    if company.erase_after:
        return False
    if not settings.CONFIRM_EMAILS:
        return True
    return Login.objects.filter(
        email_confirmed_at__isnull=False,
        user__employees__company=company,
        user__employees__role=Role.OWNER,
    ).exists()
