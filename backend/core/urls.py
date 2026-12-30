from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .spreadsheet_views import AssetExportView, AssetImportView
from .views import (
    AssetViewSet,
    BoardView,
    CategoryViewSet,
    CheckOutViewSet,
    DashboardView,
    EmployeeSummaryView,
    LocationViewSet,
    OverdueReportView,
    ReservationViewSet,
)

router = DefaultRouter()
router.include_root_view = False
router.register("assets", AssetViewSet, basename="asset")
router.register("categories", CategoryViewSet, basename="category")
router.register("locations", LocationViewSet, basename="location")
router.register("checkouts", CheckOutViewSet, basename="checkout")
router.register("reservations", ReservationViewSet, basename="reservation")

urlpatterns = [
    path("dashboard/", DashboardView.as_view(), name="dashboard"),
    path("board/", BoardView.as_view(), name="board"),
    path("assets/import/", AssetImportView.as_view(), name="asset-import"),
    path("assets/export/", AssetExportView.as_view(), name="asset-export"),
    path("", include(router.urls)),
    path(
        "employees/<str:employee_code>/summary/",
        EmployeeSummaryView.as_view(),
        name="employee-summary",
    ),
    path("reports/overdue/", OverdueReportView.as_view(), name="overdue-report"),
]
