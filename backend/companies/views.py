from typing import Any, cast

from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as WeakPassword
from django.http import Http404
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny, BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from common.errors import REFUSAL
from common.pagination import CursorPages
from common.views import CompanyScoped, valid
from core.models import Employee

from . import services
from .access import access_of, requires
from .authentication import tokens_for
from .demo import create_demo_company
from .exceptions import WrongCredentials
from .models import ApiKey
from .roles import Can
from .serializers import (
    AcceptInvitationInput,
    ApiKeySerializer,
    CompanySerializer,
    EmployeeSerializer,
    InvitationPreviewSerializer,
    InvitationSerializer,
    InvitationTokenInput,
    MeSerializer,
    NewApiKeySerializer,
    SignedInSerializer,
    SignInInput,
    SignUpInput,
    SwitchInput,
)


def signed_in_as(person: Employee, status_code: int = status.HTTP_200_OK) -> Response:
    data = {**tokens_for(person), "company": person.company}
    return Response(SignedInSerializer(data).data, status=status_code)


class PublicView(APIView):
    """Works without signing in, so it's rate limited to slow down guessing."""

    permission_classes = [AllowAny]
    authentication_classes: list[Any] = []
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


class SignInView(PublicView):
    @extend_schema(request=SignInInput, responses={200: SignedInSerializer, 401: REFUSAL})
    def post(self, request: Request) -> Response:
        """Exchanges an email and password for tokens."""
        data = valid(SignInInput, request)
        user = authenticate(request, username=data["email"], password=data["password"])
        if user is None:
            raise WrongCredentials()
        person, _ = services.choose_place(user, data.get("company"))
        return signed_in_as(person)


class SwitchCompanyView(APIView):
    @extend_schema(request=SwitchInput, responses={200: SignedInSerializer, 403: REFUSAL})
    def post(self, request: Request) -> Response:
        """Tokens for another company you belong to."""
        company = valid(SwitchInput, request)["company"]
        person, _ = services.choose_place(cast(User, request.user), company)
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
        """Changes the company's name or time zone. Owners only."""
        company = access_of(request).person.company
        serializer = CompanySerializer(company, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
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
    @action(detail=True, methods=["post"])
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
