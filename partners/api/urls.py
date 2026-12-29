"""Маршруты относительно /api/v1/partners/."""

from django.urls import path

from .views import PriceImportDetailView, PriceImportUploadView

app_name = "partners"

urlpatterns = [
    path("price-imports/", PriceImportUploadView.as_view(), name="price-import-create"),
    path(
        "price-imports/<int:pk>/",
        PriceImportDetailView.as_view(),
        name="price-import-detail",
    ),
]
