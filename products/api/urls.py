"""Read-only catalog routes mounted under /api/v1/."""

from rest_framework.routers import SimpleRouter

from .views import CategoryViewSet, ProductInfoViewSet, ShopViewSet

app_name = "catalog"

router = SimpleRouter()
router.register("shops", ShopViewSet, basename="shop")
router.register("categories", CategoryViewSet, basename="category")
router.register("offers", ProductInfoViewSet, basename="offer")

urlpatterns = router.urls
