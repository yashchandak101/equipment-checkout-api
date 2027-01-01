from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import account_views, views

router = DefaultRouter()
router.include_root_view = False
router.register("employees", views.EmployeeViewSet, basename="employee")
router.register("api-keys", views.ApiKeyViewSet, basename="api-key")

urlpatterns = [
    path("signup/", views.SignUpView.as_view(), name="sign-up"),
    path("demo/", views.DemoView.as_view(), name="demo"),
    path("demo/person/", views.DemoPersonView.as_view(), name="demo-person"),
    path("auth/token/", views.SignInView.as_view(), name="sign-in"),
    path("auth/token/refresh/", views.RefreshView.as_view(), name="sign-in-refresh"),
    path("auth/switch/", views.SwitchCompanyView.as_view(), name="switch-company"),
    path("auth/sign-out/", account_views.SignOutView.as_view(), name="sign-out"),
    path(
        "auth/forgot-password/", account_views.ForgotPasswordView.as_view(), name="forgot-password"
    ),
    path("auth/reset-password/", account_views.ResetPasswordView.as_view(), name="reset-password"),
    path("auth/confirm-email/", account_views.ConfirmEmailView.as_view(), name="confirm-email"),
    path("phone-link/", views.PhoneLinkView.as_view(), name="phone-link"),
    path("phone-link/claim/", views.PhoneLinkClaimView.as_view(), name="phone-link-claim"),
    path("me/", views.MeView.as_view(), name="me"),
    path("me/login/", account_views.LoginView.as_view(), name="login"),
    path("me/password/", account_views.ChangePasswordView.as_view(), name="change-password"),
    path(
        "me/sign-out-everywhere/",
        account_views.SignOutEverywhereView.as_view(),
        name="sign-out-everywhere",
    ),
    path("me/second-step/", account_views.SecondStepView.as_view(), name="second-step"),
    path(
        "me/second-step/confirm/",
        account_views.ConfirmSecondStepView.as_view(),
        name="confirm-second-step",
    ),
    path(
        "me/second-step/stop/", account_views.StopSecondStepView.as_view(), name="stop-second-step"
    ),
    path(
        "me/confirm-email/", account_views.SendConfirmationView.as_view(), name="send-confirmation"
    ),
    path("company/", views.CompanyView.as_view(), name="company"),
    path("invitations/preview/", views.InvitationPreviewView.as_view(), name="invitation-preview"),
    path("invitations/accept/", views.InvitationAcceptView.as_view(), name="invitation-accept"),
    path("", include(router.urls)),
]
