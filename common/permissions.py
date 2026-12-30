from typing import cast

from django.contrib.auth.models import User
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView


def signed_in(request: Request) -> User:
    """The person making the request. Permissions have already refused anyone else."""
    return cast(User, request.user)


def requires(permission: str) -> type[BasePermission]:
    class HasPermission(BasePermission):
        def has_permission(self, request: Request, view: APIView) -> bool:
            return request.user.has_perm(permission)

    return HasPermission
