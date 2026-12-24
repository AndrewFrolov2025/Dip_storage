from collections.abc import Mapping

from rest_framework import serializers

from .states import OrderStatus, SupplierOrderStatus

from .models import (
    Order,
    OrderItem,
    OrderStatusHistory,
    SupplierOrder,
)


class OrderItemSerializer(serializers.ModelSerializer):
    line_total = serializers.DecimalField(max_digits=24, decimal_places=2, read_only=True)

    class Meta:
        model = OrderItem
        fields = (
            "id",
            "product_info",
            "product_name",
            "shop_name",
            "product_model",
            "external_id",
            "quantity",
            "unit_price",
            "line_total",
            "supplier_order",
        )
        read_only_fields = fields


class SupplierOrderSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(many=True, read_only=True)
    status_display = serializers.SerializerMethodField()

    class Meta:
        model = SupplierOrder
        fields = (
            "id",
            "shop",
            "shop_name",
            "status",
            "status_display",
            "total_amount",
            "items",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields

    def get_status_display(self, obj):
        return obj.get_status_display()


class OrderStatusHistorySerializer(
    serializers.ModelSerializer,
):
    previous_status_display = serializers.SerializerMethodField()
    new_status_display = serializers.SerializerMethodField()

    class Meta:
        model = OrderStatusHistory
        fields = (
            "id",
            "previous_status",
            "previous_status_display",
            "new_status",
            "new_status_display",
            "changed_by",
            "comment",
            "created_at",
        )
        read_only_fields = fields

    def get_previous_status_display(self, obj):
        if not obj.previous_status:
            return None

        return obj.get_previous_status_display()

    def get_new_status_display(self, obj):
        return obj.get_new_status_display()


class OrderListSerializer(serializers.ModelSerializer):
    status_display = serializers.SerializerMethodField()
    items_count = serializers.IntegerField(
        source="items.count",
        read_only=True,
    )

    class Meta:
        model = Order
        fields = (
            "id",
            "status",
            "status_display",
            "total_amount",
            "items_count",
            "created_at",
            "placed_at",
        )
        read_only_fields = fields

    def get_status_display(self, obj):
        return obj.get_status_display()


class OrderDetailSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(many=True, read_only=True)
    supplier_orders = SupplierOrderSerializer(
        many=True,
        read_only=True,
    )
    status_history = OrderStatusHistorySerializer(
        many=True,
        read_only=True,
    )
    status_display = serializers.SerializerMethodField()
    total = serializers.DecimalField(max_digits=24, decimal_places=2, read_only=True)

    class Meta:
        model = Order
        fields = (
            "id",
            "user",
            "contact",
            "status",
            "status_display",
            "delivery_snapshot",
            "total_amount",
            "total",
            "comment",
            "items",
            "supplier_orders",
            "status_history",
            "created_at",
            "updated_at",
            "placed_at",
        )
        read_only_fields = fields

    def get_status_display(self, obj):
        return obj.get_status_display()


class InputSerializer(serializers.Serializer):
    """Отклоняет лишние поля вместо их молчаливого игнорирования."""

    def to_internal_value(self, data):
        if isinstance(data, Mapping):
            unknown = set(data) - set(self.fields)
            if unknown:
                raise serializers.ValidationError({
                    key: ["Это поле не принимается."] for key in sorted(unknown)
                })
        return super().to_internal_value(data)


class CheckoutSerializer(InputSerializer):
    """Корзину определяет сервис по текущему пользователю."""

    contact_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    comment = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=2000,
    )


class OrderStatusUpdateSerializer(InputSerializer):
    status = serializers.ChoiceField(
        choices=[pair for pair in OrderStatus.choices if pair[0] != OrderStatus.BASKET],
    )
    comment = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=2000,
    )


class SupplierStatusUpdateSerializer(OrderStatusUpdateSerializer):
    status = serializers.ChoiceField(choices=SupplierOrderStatus.choices)


class QuantitySerializer(InputSerializer):
    quantity = serializers.IntegerField(min_value=1, max_value=2**31 - 1)


class AddItemSerializer(QuantitySerializer):
    product_info_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)


class BasketSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(many=True, read_only=True)
    total = serializers.DecimalField(max_digits=24, decimal_places=2, read_only=True)

    class Meta:
        model = Order
        fields = ("id", "items", "total")
        read_only_fields = fields
