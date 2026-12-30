from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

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
    path("phone-link/", views.PhoneLinkView.as_view(), name="phone-link"),
    path("phone-link/claim/", views.PhoneLinkClaimView.as_view(), name="phone-link-claim"),
    path("me/", views.MeView.as_view(), name="me"),
    path("company/", views.CompanyView.as_view(), name="company"),
    path("invitations/preview/", views.InvitationPreviewView.as_view(), name="invitation-preview"),
    path("invitations/accept/", views.InvitationAcceptView.as_view(), name="invitation-accept"),
    path("", include(router.urls)),
]
