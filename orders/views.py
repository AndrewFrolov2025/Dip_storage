"""API корзины, оформленных заказов и заказов поставщика."""

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.permissions import BasePermission, IsAdminUser, IsAuthenticated
from rest_framework.response import Response

from . import serializers as forms
from . import services, workflows
from .api_errors import OrderErrorMixin
from .models import Order, SupplierOrder
from .states import OrderStatus


class IsBuyer(BasePermission):
    def has_permission(self, request, view):
        return getattr(request.user, "type", None) == "buyer"


class IsSupplier(BasePermission):
    def has_permission(self, request, view):
        return getattr(request.user, "type", None) == "shop"


def _pk(value):
    if not value or len(value) > 19 or not value.isdecimal():
        raise NotFound()
    number = int(value)
    if not 0 < number < 2**63:
        raise NotFound()
    return number


class ApiMixin(OrderErrorMixin):
    lookup_value_regex = r"[0-9]{1,19}"

    def get_object(self):
        _pk(self.kwargs.get("pk"))
        return super().get_object()

    def validated(self):
        serializer = self.get_serializer(data=self.request.data)
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data


class BasketViewSet(ApiMixin, viewsets.GenericViewSet):
    """Чтение пустой корзины не создаёт строк в БД."""

    permission_classes = (IsAuthenticated, IsBuyer)
    serializer_class = forms.BasketSerializer

    def get_serializer_class(self):
        if self.action == "add":
            return forms.AddItemSerializer
        if self.action == "item":
            return forms.QuantitySerializer
        return self.serializer_class

    def list(self, request, **kwargs):
        basket = Order.objects.filter(
            user=request.user, status=OrderStatus.BASKET,
        ).prefetch_related("items").first()
        if basket is None:
            return Response({"id": None, "items": [], "total": "0.00"})
        return Response(self.get_serializer(basket).data)

    @action(detail=False, methods=["post"], url_path="items")
    def add(self, request, **kwargs):
        item = services.add_item(user=request.user, **self.validated())
        return Response(forms.OrderItemSerializer(item).data)

    @action(detail=False, methods=["patch", "delete"], url_path=r"items/(?P<item_id>[0-9]{1,19})")
    def item(self, request, item_id=None, **kwargs):
        item_id = _pk(item_id)
        if request.method == "DELETE":
            services.remove_item(user=request.user, item_id=item_id)
            return Response(status=status.HTTP_204_NO_CONTENT)
        item = services.set_item_quantity(
            user=request.user, item_id=item_id, **self.validated(),
        )
        return Response(forms.OrderItemSerializer(item).data)


class OrderViewSet(ApiMixin, viewsets.ReadOnlyModelViewSet):
    """Нет общего PATCH заказа: доступны только явно описанные действия."""

    permission_classes = (IsAuthenticated, IsBuyer | IsAdminUser)
    serializer_class = forms.OrderDetailSerializer

    def get_permissions(self):
        if self.action in ("create", "cancel"):
            return [IsAuthenticated(), IsBuyer()]
        return super().get_permissions()

    def get_queryset(self):
        qs = Order.objects.exclude(status=OrderStatus.BASKET).order_by("-placed_at", "-pk")
        if not self.request.user.is_staff:
            qs = qs.filter(user=self.request.user)
        if self.action == "list":
            return qs.prefetch_related("items")
        return qs.prefetch_related("items", "supplier_orders__items", "status_history")

    def get_serializer_class(self):
        return {
            "list": forms.OrderListSerializer,
            "create": forms.CheckoutSerializer,
            "update_status": forms.OrderStatusUpdateSerializer,
        }.get(self.action, self.serializer_class)

    def create(self, request, **kwargs):
        order = services.checkout(user=request.user, **self.validated())
        return Response(forms.OrderDetailSerializer(order).data, status=201)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None, **kwargs):
        order = workflows.cancel_order(order_id=_pk(pk), actor=request.user)
        return Response(forms.OrderDetailSerializer(order).data)

    @action(detail=True, methods=["patch"], url_path="status", permission_classes=[IsAdminUser])
    def update_status(self, request, pk=None, **kwargs):
        order = workflows.update_order(
            order_id=_pk(pk), actor=request.user, **self.validated(),
        )
        return Response(forms.OrderDetailSerializer(order).data)


class SupplierOrderViewSet(ApiMixin, viewsets.ReadOnlyModelViewSet):
    """Поставщик получает только собственные части, без чужих позиций."""

    permission_classes = (IsAuthenticated, IsSupplier)
    serializer_class = forms.SupplierOrderSerializer

    def get_queryset(self):
        return SupplierOrder.objects.filter(
            shop__user=self.request.user,
        ).exclude(order__status=OrderStatus.BASKET).prefetch_related("items").order_by("-pk")

    def get_serializer_class(self):
        if self.action == "update_status":
            return forms.SupplierStatusUpdateSerializer
        return self.serializer_class

    @action(detail=True, methods=["patch"], url_path="status")
    def update_status(self, request, pk=None, **kwargs):
        part = workflows.update_supplier_order(
            part_id=_pk(pk), actor=request.user, **self.validated(),
        )
        return Response(forms.SupplierOrderSerializer(part).data)
