"""Read-only catalog endpoints for authenticated users."""

from rest_framework.permissions import IsAuthenticated
from rest_framework.viewsets import ReadOnlyModelViewSet

from products.api.filters import OfferFilterBackend
from products.api.serializers import (
    CategorySerializer,
    ProductInfoSerializer,
    ShopSerializer,
)
from products.models import Category, ProductInfo, Shop
from products.selectors import with_product_parameters


def _visible_offers():
    """Keep out-of-stock offers visible, but hide disabled offers and shops."""
    return ProductInfo.objects.filter(is_active=True, shop__state=True)


class CatalogReadOnlyViewSet(ReadOnlyModelViewSet):
    """Shared access policy for the catalog."""

    permission_classes = (IsAuthenticated,)


class ShopViewSet(CatalogReadOnlyViewSet):
    """List and retrieve enabled shops."""

    serializer_class = ShopSerializer
    queryset = Shop.objects.filter(state=True).order_by("name", "pk")


class CategoryViewSet(CatalogReadOnlyViewSet):
    """Show only categories represented in the visible catalog."""

    serializer_class = CategorySerializer
    queryset = Category.objects.filter(
        pk__in=_visible_offers().order_by().values("product__category_id"),
    ).order_by("name", "pk")


class ProductInfoViewSet(CatalogReadOnlyViewSet):
    """List and retrieve offers by ProductInfo primary key."""

    serializer_class = ProductInfoSerializer
    filter_backends = (OfferFilterBackend,)
    queryset = with_product_parameters(
        _visible_offers().select_related("product__category", "shop").order_by("pk")
    )
