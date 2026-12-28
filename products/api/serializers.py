from rest_framework import serializers

from products.models import (
    Category,
    Product,
    ProductInfo,
    ProductParameter,
    Shop,
)


class ProductParameterSerializer(serializers.ModelSerializer):
    """Read-only product parameter representation."""

    name = serializers.CharField(
        source="parameter.name",
        read_only=True,
    )

    class Meta:
        model = ProductParameter
        fields = (
            "name",
            "value",
        )
        read_only_fields = fields


class ShopSerializer(serializers.ModelSerializer):
    """Read-only shop representation for the product catalog."""

    class Meta:
        model = Shop
        fields = (
            "id",
            "name",
            "url",
            "state",
        )
        read_only_fields = fields


class CategorySerializer(serializers.ModelSerializer):
    """Read-only category representation for the product catalog."""

    class Meta:
        model = Category
        fields = (
            "id",
            "name",
        )
        read_only_fields = fields


class ProductSerializer(serializers.ModelSerializer):
    """Read-only product representation for the product catalog."""

    category = CategorySerializer(
        read_only=True,
    )

    class Meta:
        model = Product
        fields = (
            "id",
            "name",
            "category",
        )
        read_only_fields = fields


class ProductInfoSerializer(serializers.ModelSerializer):
    """Read-only product offer representation for the product catalog."""

    product = ProductSerializer(
        read_only=True,
    )

    shop = ShopSerializer(
        read_only=True,
    )

    parameters = ProductParameterSerializer(
        many=True,
        read_only=True,
    )

    is_available = serializers.BooleanField(
        read_only=True,
    )

    class Meta:
        model = ProductInfo
        fields = (
            "id",
            "external_id",
            "model",
            "quantity",
            "price",
            "price_rrc",
            "is_available",
            "product",
            "shop",
            "parameters",
        )
        read_only_fields = fields
