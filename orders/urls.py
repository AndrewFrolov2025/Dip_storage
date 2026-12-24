from rest_framework.routers import DefaultRouter

from .views import BasketViewSet, OrderViewSet, SupplierOrderViewSet

router = DefaultRouter()
router.register(
    r"orders",
    OrderViewSet,
    basename="orders",
)

router.register(r"basket", BasketViewSet, basename="basket")
router.register(r"supplier/orders", SupplierOrderViewSet, basename="supplier-orders")

urlpatterns = router.urls
