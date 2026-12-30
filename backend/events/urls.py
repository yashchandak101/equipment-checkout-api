from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import ActivityView, AssetHistoryView, WebhookDeliveryViewSet, WebhookViewSet

router = DefaultRouter()
router.include_root_view = False
router.register("webhooks", WebhookViewSet, basename="webhook")
router.register("webhook-deliveries", WebhookDeliveryViewSet, basename="webhook-delivery")

urlpatterns = [
    path("", include(router.urls)),
    path("activity/", ActivityView.as_view(), name="activity"),
    path("assets/<int:asset_id>/history/", AssetHistoryView.as_view(), name="asset-history"),
]
