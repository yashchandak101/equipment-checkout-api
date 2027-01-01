from django.contrib import admin
from django.urls import include, path

from .metrics import metrics

urlpatterns = [
    path("admin/", admin.site.urls),
    path("metrics", metrics, name="metrics"),
    path("api/v1/", include("common.urls")),
    path("api/v1/", include("companies.urls")),
    # Before the equipment, where "import" would be the number of an item.
    path("api/v1/", include("spreadsheets.urls")),
    path("api/v1/", include("core.urls")),
    path("api/v1/", include("events.urls")),
    path("api/v1/", include("live.urls")),
    path("api/v1/", include("photos.urls")),
    path("api/v1/", include("rentals.urls")),
    path("api/v1/", include("money.urls")),
    path("api/v1/", include("search.urls")),
    path("api/v1/", include("tracking.urls")),
    path("api/v1/", include("storeroom.urls")),
    path("api/v1/", include("reports.urls")),
    path("api/v1/", include("predictions.urls")),
    path("api/v1/", include("documents.urls")),
    path("api/v1/", include("assistant.urls")),
]

handler404 = "common.errors.not_found"
handler500 = "common.errors.server_error"
