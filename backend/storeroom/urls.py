from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.include_root_view = False
router.register("racks", views.RackViewSet, basename="rack")

urlpatterns = [
    path("assets/<int:asset_id>/spot/", views.SpotView.as_view(), name="asset-spot"),
    path("", include(router.urls)),
]
