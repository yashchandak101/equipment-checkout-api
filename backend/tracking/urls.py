from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.include_root_view = False
router.register("trackers", views.TrackerViewSet, basename="tracker")
router.register("zones", views.ZoneViewSet, basename="zone")
router.register("alerts", views.AlertViewSet, basename="alert")

urlpatterns = [
    path("map/", views.MapView.as_view(), name="map"),
    path("", include(router.urls)),
]
