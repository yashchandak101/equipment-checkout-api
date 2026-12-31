from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import MonthReportView, ProductReportView, UseReportView, WorkbookViewSet

router = DefaultRouter()
router.include_root_view = False
router.register("reports/workbooks", WorkbookViewSet, basename="workbook")

urlpatterns = [
    path("reports/months/", MonthReportView.as_view(), name="month-report"),
    path("reports/use/", UseReportView.as_view(), name="use-report"),
    path("reports/products/", ProductReportView.as_view(), name="product-report"),
    path("", include(router.urls)),
]
