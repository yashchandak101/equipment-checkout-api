from rest_framework_simplejwt.views import TokenObtainPairView


class SignInView(TokenObtainPairView):
    """Exchanges a username and password for tokens. Rate limited to slow down guessing."""

    throttle_scope = "sign-in"
