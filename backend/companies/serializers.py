from typing import Any
from zoneinfo import available_timezones

from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from core.models import Employee

from .models import ApiKey, Company, Invitation
from .roles import Can, Role


class LowercaseEmail(serializers.EmailField):
    """One person, one account, however they type their email."""

    def to_internal_value(self, data: Any) -> str:
        return super().to_internal_value(data).lower()


class NewPassword(serializers.CharField):
    def __init__(self, **kwargs: Any) -> None:
        super().__init__(max_length=128, trim_whitespace=False, write_only=True, **kwargs)
        self.validators.append(validate_password)


class CompanySerializer(serializers.ModelSerializer):
    demo_ends_at = serializers.DateTimeField(
        source="erase_after",
        read_only=True,
        allow_null=True,
        help_text="Only for demo companies: when everything in it is erased.",
    )

    class Meta:
        model = Company
        fields = [
            "name",
            "slug",
            "timezone",
            "items_per_person",
            "longest_loan_days",
            "monthly_report",
            "predicts_late",
            "uses_assistant",
            "demo_ends_at",
        ]
        read_only_fields = ["slug"]

    def validate_timezone(self, name: str) -> str:
        if name not in available_timezones():
            raise serializers.ValidationError("Use a name such as Asia/Kolkata.")
        return name


class SignUpInput(serializers.Serializer):
    company_name = serializers.CharField(max_length=120)
    full_name = serializers.CharField(max_length=120)
    email = LowercaseEmail(max_length=150)
    password = NewPassword()


class SignInInput(serializers.Serializer):
    email = LowercaseEmail()
    password = serializers.CharField(max_length=128, trim_whitespace=False, write_only=True)
    code = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
        max_length=40,
        write_only=True,
        help_text="From the authenticator app, or a recovery code. It's refused with `code_needed`"
        " if this account has a second step and there's no code.",
    )
    company = serializers.SlugField(
        required=False, help_text="For people in several companies. The first one by default."
    )


class SwitchInput(serializers.Serializer):
    company = serializers.SlugField()


class DemoPersonInput(serializers.Serializer):
    employee_code = serializers.CharField(max_length=16)


class SignedInSerializer(serializers.Serializer):
    access = serializers.CharField(
        help_text="Send this as a bearer token. It works for 15 minutes."
    )
    refresh = serializers.CharField(help_text="Exchange this for a new pair within 7 days.")
    company = CompanySerializer()


class ForgotPasswordInput(serializers.Serializer):
    email = LowercaseEmail(max_length=150)


class ResetPasswordInput(serializers.Serializer):
    token = serializers.CharField(max_length=200)
    password = NewPassword()


class RefreshTokenInput(serializers.Serializer):
    refresh = serializers.CharField(max_length=2000)


class TokenInput(serializers.Serializer):
    token = serializers.CharField(max_length=500)


class PasswordInput(serializers.Serializer):
    password = serializers.CharField(max_length=128, trim_whitespace=False, write_only=True)


class ChangePasswordInput(serializers.Serializer):
    current = serializers.CharField(max_length=128, trim_whitespace=False, write_only=True)
    password = NewPassword()


class CodeInput(serializers.Serializer):
    code = serializers.CharField(max_length=12)


class SecondStepSerializer(serializers.Serializer):
    secret = serializers.CharField(help_text="For typing it in by hand.")
    link = serializers.CharField(help_text="Show this as a QR code.")


class RecoveryCodesSerializer(serializers.Serializer):
    recovery_codes = serializers.ListField(child=serializers.CharField())


class LoginSerializer(serializers.Serializer):
    has_password = serializers.BooleanField(help_text="People in a demo don't have one.")
    has_second_step = serializers.BooleanField()
    recovery_codes_left = serializers.IntegerField()


class PhoneLinkSerializer(serializers.Serializer):
    code = serializers.CharField()
    valid_seconds = serializers.IntegerField()


class PhoneLinkClaimInput(serializers.Serializer):
    code = serializers.CharField(max_length=100)


class MeSerializer(serializers.Serializer):
    full_name = serializers.CharField(source="person.full_name")
    email = serializers.EmailField(source="person.email")
    employee_code = serializers.CharField(source="person.employee_code")
    role = serializers.ChoiceField(source="person.role", choices=Role.choices)
    permissions = serializers.ListField(child=serializers.ChoiceField(choices=Can.choices))
    company = CompanySerializer(source="person.company")
    companies = CompanySerializer(many=True, help_text="Every company you can switch to.")
    has_to_confirm_email = serializers.BooleanField(
        help_text="Until an owner has, nothing is sent to other people for their company."
    )
    has_tracking = serializers.BooleanField(
        help_text="Whether this installation can follow trackers on a map."
    )


class EmployeeSerializer(serializers.ModelSerializer):
    email = LowercaseEmail(max_length=150)
    can_sign_in = serializers.SerializerMethodField()

    class Meta:
        model = Employee
        fields = [
            "id",
            "employee_code",
            "full_name",
            "email",
            "role",
            "is_active",
            "can_sign_in",
        ]
        extra_kwargs = {"employee_code": {"required": False}}

    def get_can_sign_in(self, person: Employee) -> bool:
        return person.user_id is not None


class InvitationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Invitation
        fields = ["id", "expires_at"]


class InvitationTokenInput(serializers.Serializer):
    token = serializers.CharField(max_length=100)


class InvitationPreviewSerializer(serializers.Serializer):
    company = CompanySerializer()
    full_name = serializers.CharField(source="employee.full_name")
    email = serializers.EmailField(source="employee.email")
    has_account = serializers.BooleanField()


class AcceptInvitationInput(InvitationTokenInput):
    password = serializers.CharField(
        max_length=128,
        trim_whitespace=False,
        write_only=True,
        help_text="A new password, or your current one if you already have an account.",
    )
    code = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
        max_length=40,
        write_only=True,
        help_text="If your account has a second step, like at sign-in.",
    )


class ApiKeySerializer(serializers.ModelSerializer):
    created_by = serializers.CharField(source="created_by.full_name", read_only=True)
    permissions = serializers.ListField(
        child=serializers.ChoiceField(choices=Can.choices), required=False
    )

    class Meta:
        model = ApiKey
        fields = [
            "id",
            "name",
            "shown_as",
            "permissions",
            "created_by",
            "created_at",
            "last_used_at",
        ]
        read_only_fields = ["shown_as", "created_at", "last_used_at"]


class NewApiKeySerializer(ApiKeySerializer):
    key = serializers.CharField(help_text="The key itself. It isn't shown again.")

    class Meta(ApiKeySerializer.Meta):
        fields = [*ApiKeySerializer.Meta.fields, "key"]
