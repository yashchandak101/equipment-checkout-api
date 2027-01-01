from django.urls import path

from .views import AssetExportView, AssetImportView

urlpatterns = [
    path("assets/import/", AssetImportView.as_view(), name="asset-import"),
    path("assets/export/", AssetExportView.as_view(), name="asset-export"),
]
