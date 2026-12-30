"""How the API docs describe the two ways to sign in."""

from drf_spectacular.contrib.rest_framework_simplejwt import SimpleJWTScheme
from drf_spectacular.extensions import OpenApiAuthenticationExtension

from .authentication import ApiKeyAuthentication, TokenAuthentication


class TokenScheme(SimpleJWTScheme):
    target_class = TokenAuthentication  # type: ignore[assignment]
    name = "token"


class ApiKeyScheme(OpenApiAuthenticationExtension):
    target_class = ApiKeyAuthentication
    name = "apiKey"

    def get_security_definition(self, auto_schema: object) -> dict[str, str]:
        return {
            "type": "http",
            "scheme": "bearer",
            "description": "An API key that starts with kr_",
        }
