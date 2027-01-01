import time
from contextlib import suppress
from typing import Any, cast

from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache
from django.core.exceptions import ValidationError as WeakPassword
from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from redis.exceptions import RedisError
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny, BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import InvalidToken
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.views import TokenRefreshView

from common.errors import REFUSAL
from common.pagination import CursorPages
from common.queue import wake
from common.throttling import ScopedThrottle
from common.views import CompanyScoped, valid
from core.models import Employee

from . import accounts, phone_link, services
from .access import IsSession, access_of, requires
from .authentication import tokens_for
from .demo import create_demo_company
from .exceptions import PhoneLinkNotValid
from .models import ApiKey, digest, generation_of
from .roles import Can
from .serializers import (
    AcceptInvitationInput,
    ApiKeySerializer,
    CompanySerializer,
    DemoPersonInput,
    EmployeeSerializer,
    InvitationPreviewSerializer,
    InvitationSerializer,
    InvitationTokenInput,
    MeSerializer,
    NewApiKeySerializer,
    PhoneLinkClaimInput,
    PhoneLinkSerializer,
    SignedInSerializer,
    SignInInput,
    SignUpInput,
    SwitchInput,
)


def signed_in_as(person: Employee, status_code: int = status.HTTP_200_OK) -> Response:
    data = {**tokens_for(person), "company": person.company}
    return Response(SignedInSerializer(data).data, status=status_code)


class PublicView(APIView):
    """Works without signing in, so it's rate limited to slow down guessing. That's the only limit
    here, so a large office behind one address only needs one setting."""

    permission_classes = [AllowAny]
    authentication_classes: list[Any] = []
    throttle_classes = [ScopedThrottle]
    throttle_scope = "sign-in"


class SignUpView(PublicView):
    @extend_schema(request=SignUpInput, responses={201: SignedInSerializer, 409: REFUSAL})
    def post(self, request: Request) -> Response:
        """Creates a company with you as its owner, and signs you in."""
        return signed_in_as(services.sign_up(**valid(SignUpInput, request)), 201)


class DemoView(PublicView):
    throttle_scope = "demo"

    @extend_schema(request=None, responses={201: SignedInSerializer, 404: REFUSAL})
    def post(self, request: Request) -> Response:
        """A company of your own to try, full of example data. It's erased after a day."""
        if not settings.DEMO_COMPANIES:
            raise Http404
        return signed_in_as(create_demo_company(), 201)


class DemoPersonView(APIView):
    """Shows a demo company the way someone else in it sees it. Real companies don't have this."""

    permission_classes = [IsSession]

    @extend_schema(request=DemoPersonInput, responses={200: SignedInSerializer, 404: REFUSAL})
    def post(self, request: Request) -> Response:
        company = access_of(request).person.company
        if company.erase_after is None:
            raise Http404
        code = valid(DemoPersonInput, request)["employee_code"]
        people = Employee.objects.select_related("company", "user").exclude(user=None)
        return signed_in_as(
            get_object_or_404(people, company=company, employee_code=code, is_active=True)
        )


class SignInView(PublicView):
    @extend_schema(request=SignInInput, responses={200: SignedInSerializer, 401: REFUSAL})
    def post(self, request: Request) -> Response:
        """Exchanges an email and password for tokens."""
        data = valid(SignInInput, request)
        user = accounts.check_sign_in(data["email"], data["password"], data["code"])
        person, _ = services.choose_place(user, data.get("company"))
        return signed_in_as(person)


class RefreshInput(TokenRefreshSerializer):
    def validate(self, attrs: dict[str, Any]) -> dict[str, str]:
        token = self.token_class(attrs["refresh"])
        user = User.objects.select_related("login").filter(pk=token.get("user_id")).first()
        if user is None or token.get("generation", 0) != generation_of(user):
            raise InvalidToken("You signed out everywhere, or changed your password.")
        return super().validate(attrs)


class RefreshView(TokenRefreshView):
    """Exchanges a refresh token for a new pair. The old one stops working.

    Two browser tabs often do this at the same moment with the same token. The second one
    would be refused and sign the person out. So for a few seconds, the same token gets the
    same answer again.
    """

    SAME_ANSWER_FOR = 20
    serializer_class = RefreshInput

    def post(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        body = request.data if isinstance(request.data, dict) else {}
        key = f"refresh:{digest(str(body.get('refresh', '')))}"
        if (answer := self.earlier_answer(key)) is not None:
            return Response(answer)
        response = super().post(request, *args, **kwargs)
        with suppress(RedisError):
            cache.set(key, response.data, self.SAME_ANSWER_FOR)
        return response

    def earlier_answer(self, key: str) -> Any:
        """The answer another request just got for this token, waiting for it if needed."""
        with suppress(RedisError):
            if cache.add(f"{key}:busy", 1, 5):
                return cache.get(key)
            for _ in range(20):
                if (answer := cache.get(key)) is not None:
                    return answer
                time.sleep(0.05)
        return None


class SwitchCompanyView(APIView):
    permission_classes = [IsSession]

    @extend_schema(request=SwitchInput, responses={200: SignedInSerializer, 403: REFUSAL})
    def post(self, request: Request) -> Response:
        """Tokens for another company you belong to."""
        company = valid(SwitchInput, request)["company"]
        person, _ = services.choose_place(cast(User, request.user), company)
        return signed_in_as(person)


class PhoneLinkView(APIView):
    permission_classes = [IsSession]

    @extend_schema(request=None, responses={201: PhoneLinkSerializer})
    def post(self, request: Request) -> Response:
        """A code for signing in a phone. Show it as a QR code, and the app scans it."""
        code = phone_link.issue(access_of(request).person)
        answer = {"code": code, "valid_seconds": phone_link.VALID_SECONDS}
        return Response(PhoneLinkSerializer(answer).data, status=status.HTTP_201_CREATED)


class PhoneLinkClaimView(PublicView):
    @extend_schema(request=PhoneLinkClaimInput, responses={200: SignedInSerializer, 410: REFUSAL})
    def post(self, request: Request) -> Response:
        """Exchanges a scanned code for tokens. It works once."""
        person = phone_link.claim(valid(PhoneLinkClaimInput, request)["code"])
        if person is None:
            raise PhoneLinkNotValid()
        return signed_in_as(person)


class MeView(APIView):
    @extend_schema(responses=MeSerializer)
    def get(self, request: Request) -> Response:
        """Who you are, what you may do, and which companies you can switch to."""
        access = access_of(request)
        places = services.places_of(cast(User, request.user))
        data = {
            "person": access.person,
            "permissions": sorted(access.permissions),
            "companies": [place.company for place in places],
            "has_to_confirm_email": accounts.has_to_confirm(cast(User, request.user)),
            "has_tracking": bool(settings.KAFKA_SERVERS),
        }
        return Response(MeSerializer(data).data)


class CompanyView(APIView):
    def get_permissions(self) -> list[BasePermission]:
        if self.request.method == "PATCH":
            return [requires(Can.MANAGE_COMPANY)()]
        return [IsAuthenticated()]

    @extend_schema(responses=CompanySerializer)
    def get(self, request: Request) -> Response:
        return Response(CompanySerializer(access_of(request).person.company).data)

    @extend_schema(request=CompanySerializer, responses=CompanySerializer)
    def patch(self, request: Request) -> Response:
        """Changes the company's name, time zone or lending rules. Owners only."""
        company = access_of(request).person.company
        predicted_before = company.predicts_late
        serializer = CompanySerializer(company, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        if company.predicts_late and not predicted_before:
            # Otherwise the first model would come with the next night.
            wake("predictions.tasks.learn_from", str(company.pk))
        return Response(serializer.data)


class EmployeeViewSet(
    CompanyScoped,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet[Employee],
):
    """The people in your company."""

    queryset = Employee.objects.all()
    permission_classes = [requires(Can.MANAGE_PEOPLE)]
    serializer_class = EmployeeSerializer
    pagination_class = CursorPages
    cursor_ordering = ("employee_code",)
    filterset_fields = ["role", "is_active"]
    search_fields = ["full_name", "email", "employee_code"]
    lookup_field = "employee_code"
    throttle_scope: str | None = None

    @extend_schema(responses={201: EmployeeSerializer, 409: REFUSAL})
    def create(self, request: Request) -> Response:
        """Adds someone. Invite them afterwards if they should sign in themselves."""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        person = services.add_person(access_of(request), **serializer.validated_data)
        return Response(self.get_serializer(person).data, status=status.HTTP_201_CREATED)

    @extend_schema(responses={200: EmployeeSerializer, 409: REFUSAL})
    def partial_update(self, request: Request, employee_code: str) -> Response:
        """Changes someone's details. Only an owner can change a role."""
        serializer = self.get_serializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        person = services.change_person(
            access_of(request), self.get_object().pk, **serializer.validated_data
        )
        return Response(self.get_serializer(person).data)

    @extend_schema(request=None, responses={201: InvitationSerializer, 409: REFUSAL})
    @action(detail=True, methods=["post"], throttle_scope="invite")
    def invite(self, request: Request, employee_code: str) -> Response:
        """Emails a link to join. An earlier link stops working."""
        invitation = services.invite(access_of(request), self.get_object().pk)
        return Response(InvitationSerializer(invitation).data, status=status.HTTP_201_CREATED)


class InvitationPreviewView(PublicView):
    @extend_schema(
        request=InvitationTokenInput, responses={200: InvitationPreviewSerializer, 410: REFUSAL}
    )
    def post(self, request: Request) -> Response:
        """What an invitation is for, before you accept it."""
        invitation, has_account = services.preview_invitation(
            valid(InvitationTokenInput, request)["token"]
        )
        data = {
            "company": invitation.company,
            "employee": invitation.employee,
            "has_account": has_account,
        }
        return Response(InvitationPreviewSerializer(data).data)


class InvitationAcceptView(PublicView):
    @extend_schema(request=AcceptInvitationInput, responses={200: SignedInSerializer, 410: REFUSAL})
    def post(self, request: Request) -> Response:
        """Joins the company and signs you in."""
        data = valid(AcceptInvitationInput, request)
        _, has_account = services.preview_invitation(data["token"])
        if not has_account:
            try:
                validate_password(data["password"])
            except WeakPassword as error:
                raise ValidationError({"password": error.messages}) from error
        return signed_in_as(services.accept_invitation(**data))


class ApiKeyViewSet(CompanyScoped, mixins.ListModelMixin, viewsets.GenericViewSet[ApiKey]):
    """Keys that let other programs use the API as you. Owners only."""

    queryset = ApiKey.objects.filter(revoked_at=None).select_related("created_by")
    permission_classes = [requires(Can.MANAGE_COMPANY)]
    serializer_class = ApiKeySerializer
    pagination_class = CursorPages
    cursor_ordering = ("-id",)

    @extend_schema(responses={201: NewApiKeySerializer, 403: REFUSAL})
    def create(self, request: Request) -> Response:
        """Makes a key. The answer holds the key itself, which isn't shown again."""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        api_key, key = services.create_api_key(
            access_of(request),
            name=serializer.validated_data["name"],
            permissions=serializer.validated_data.get("permissions", []),
        )
        api_key.key = key  # type: ignore[attr-defined]
        return Response(NewApiKeySerializer(api_key).data, status=status.HTTP_201_CREATED)

    @extend_schema(responses={204: None})
    def destroy(self, request: Request, pk: str) -> Response:
        """Stops a key from working, right away."""
        services.revoke_api_key(access_of(request), self.get_object())
        return Response(status=status.HTTP_204_NO_CONTENT)
