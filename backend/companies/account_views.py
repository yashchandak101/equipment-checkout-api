"""People and their own account. An API key can't do any of this."""

from typing import Any, cast

from django.contrib.auth.models import User
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from common.errors import REFUSAL
from common.queue import ask_worker
from common.throttling import is_within
from common.views import valid

from . import accounts
from .access import IsSession, access_of
from .models import digest
from .serializers import (
    ChangePasswordInput,
    CodeInput,
    ForgotPasswordInput,
    LoginSerializer,
    PasswordInput,
    RecoveryCodesSerializer,
    RefreshTokenInput,
    ResetPasswordInput,
    SecondStepSerializer,
    SignedInSerializer,
    TokenInput,
)
from .views import PublicView, signed_in_as

# Someone who didn't get the email presses the button again. Nobody needs a hundred of them.
RESET_LINKS_PER_MINUTE = 2


def user_of(request: Request) -> User:
    return cast(User, request.user)


class ForgotPasswordView(PublicView):
    @extend_schema(request=ForgotPasswordInput, responses={202: None})
    def post(self, request: Request) -> Response:
        """Emails a link to choose a new password, if there's such an account. The answer is
        always the same, and always as quick."""
        email = valid(ForgotPasswordInput, request)["email"]
        name = f"reset-link:{digest(email)}"
        if is_within(name, RESET_LINKS_PER_MINUTE) and not ask_worker(
            "companies.tasks.send_reset_link", email
        ):
            accounts.send_reset_link(email)
        return Response(status=status.HTTP_202_ACCEPTED)


class ResetPasswordView(PublicView):
    @extend_schema(request=ResetPasswordInput, responses={204: None, 410: REFUSAL})
    def post(self, request: Request) -> Response:
        """Chooses a new password with the link from the email. Everyone who's signed in to this
        account is signed out."""
        accounts.reset_password(**valid(ResetPasswordInput, request))
        return Response(status=status.HTTP_204_NO_CONTENT)


class SignOutView(PublicView):
    @extend_schema(request=RefreshTokenInput, responses={204: None})
    def post(self, request: Request) -> Response:
        """Ends this session for everyone who has a copy of it. An access token from it still
        works until it runs out, which is 15 minutes at most."""
        try:
            token: Any = RefreshToken(valid(RefreshTokenInput, request)["refresh"])
            token.blacklist()
        except TokenError:
            pass  # It doesn't work any more, and that's what they want.
        return Response(status=status.HTTP_204_NO_CONTENT)


class ConfirmEmailView(PublicView):
    @extend_schema(request=TokenInput, responses={204: None, 410: REFUSAL})
    def post(self, request: Request) -> Response:
        """Says that an email address is really theirs, with the link that we sent there."""
        accounts.confirm_email(valid(TokenInput, request)["token"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class MyAccountView(APIView):
    permission_classes = [IsSession]
    # Somebody who found an open laptop could try passwords here too.
    throttle_scope: str | None = "account"


class LoginView(MyAccountView):
    throttle_scope = None

    @extend_schema(responses=LoginSerializer)
    def get(self, request: Request) -> Response:
        """How you sign in."""
        return about_login(request)


def about_login(request: Request) -> Response:
    login = accounts.login_of(user_of(request))
    data = {
        "has_password": user_of(request).has_usable_password(),
        "has_second_step": login.has_second_step,
        "recovery_codes_left": len(login.recovery_codes),
    }
    return Response(LoginSerializer(data).data)


class ChangePasswordView(MyAccountView):
    @extend_schema(request=ChangePasswordInput, responses={200: SignedInSerializer, 403: REFUSAL})
    def post(self, request: Request) -> Response:
        """Everyone else who's signed in to this account is signed out. You get new tokens."""
        accounts.change_password(user_of(request), **valid(ChangePasswordInput, request))
        return fresh_session(request)


class SignOutEverywhereView(MyAccountView):
    @extend_schema(request=None, responses=SignedInSerializer)
    def post(self, request: Request) -> Response:
        """For a lost phone. Only this session goes on, with new tokens."""
        accounts.sign_out_everywhere(user_of(request))
        return fresh_session(request)


def fresh_session(request: Request) -> Response:
    person = access_of(request).person
    assert person.user  # noqa: S101
    person.user.refresh_from_db()
    return signed_in_as(person)


class SecondStepView(MyAccountView):
    @extend_schema(request=None, responses={201: SecondStepSerializer, 409: REFUSAL})
    def post(self, request: Request) -> Response:
        """A secret for your authenticator app. It counts once you've typed a code from it."""
        secret, link = accounts.start_second_step(user_of(request))
        answer = SecondStepSerializer({"secret": secret, "link": link})
        return Response(answer.data, status=status.HTTP_201_CREATED)


class ConfirmSecondStepView(MyAccountView):
    @extend_schema(request=CodeInput, responses={200: RecoveryCodesSerializer, 403: REFUSAL})
    def post(self, request: Request) -> Response:
        """From now on, signing in needs a code. The answer has codes for a lost phone, which
        aren't shown again."""
        codes = accounts.confirm_second_step(user_of(request), valid(CodeInput, request)["code"])
        return Response(RecoveryCodesSerializer({"recovery_codes": codes}).data)


class StopSecondStepView(MyAccountView):
    @extend_schema(request=PasswordInput, responses={200: LoginSerializer, 403: REFUSAL})
    def post(self, request: Request) -> Response:
        """Signing in only needs the password again."""
        accounts.stop_second_step(user_of(request), valid(PasswordInput, request)["password"])
        return about_login(request)


class SendConfirmationView(MyAccountView):
    @extend_schema(request=None, responses={202: None})
    def post(self, request: Request) -> Response:
        """Sends the link to confirm your email again."""
        accounts.send_confirmation(user_of(request))
        return Response(status=status.HTTP_202_ACCEPTED)
