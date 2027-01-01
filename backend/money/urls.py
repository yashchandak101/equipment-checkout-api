from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.include_root_view = False
router.register("money/entries", views.EntryViewSet, basename="entry")
router.register("money/cash/changes", views.CashChangeViewSet, basename="cash-change")
router.register("money/payouts", views.PayoutViewSet, basename="payout")
router.register("money/mismatches", views.MismatchViewSet, basename="mismatch")

urlpatterns = [
    path("money/", views.MoneyView.as_view(), name="money"),
    path("money/cash/", views.CashBoxView.as_view(), name="cash-box"),
    path("money/cash/count/", views.CashCountView.as_view(), name="cash-count"),
    path("money/cash/move/", views.CashMoveView.as_view(), name="cash-move"),
    path("payment-account/", views.PaymentAccountView.as_view(), name="payment-account"),
    path("", include(router.urls)),
]
