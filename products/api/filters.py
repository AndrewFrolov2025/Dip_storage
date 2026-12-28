"""Query parameters for the public offer list."""

from django.db.models import Q
from rest_framework import serializers
from rest_framework.filters import BaseFilterBackend

from products.models import ProductInfo


_PRICE = ProductInfo._meta.get_field("price")
_ORDERING = {
    "id": "pk",
    "name": "product__name",
    "price": "price",
    "quantity": "quantity",
    "model": "model",
}


def _price_field():
    return serializers.DecimalField(
        max_digits=_PRICE.max_digits,
        decimal_places=_PRICE.decimal_places,
        min_value=0,
        required=False,
    )


class OfferQuerySerializer(serializers.Serializer):
    shop_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1, required=False)
    category_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1, required=False)
    min_price = _price_field()
    max_price = _price_field()
    in_stock = serializers.BooleanField(required=False)
    search = serializers.CharField(max_length=150, required=False)
    ordering = serializers.ChoiceField(
        choices=[prefix + key for key in _ORDERING for prefix in ("", "-")],
        required=False,
    )

    def validate(self, attrs):
        lower = attrs.get("min_price")
        upper = attrs.get("max_price")
        if lower is not None and upper is not None and lower > upper:
            raise serializers.ValidationError({
                "max_price": "Верхняя граница цены не может быть меньше нижней.",
            })
        return attrs


class OfferFilterBackend(BaseFilterBackend):
    """Narrow the visible queryset, never rebuild it from the manager."""

    def filter_queryset(self, request, queryset, view):
        if getattr(view, "action", None) != "list":
            return queryset

        params = request.query_params
        repeated = {
            key: ["Укажите параметр только один раз."]
            for key in OfferQuerySerializer().fields
            if len(params.getlist(key)) > 1
        }
        if repeated:
            raise serializers.ValidationError(repeated)

        # A plain dict keeps an omitted BooleanField distinct from false.
        serializer = OfferQuerySerializer(data=params.dict())
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        lookups = {
            "shop_id": "shop_id",
            "category_id": "product__category_id",
            "min_price": "price__gte",
            "max_price": "price__lte",
        }
        queryset = queryset.filter(**{
            lookup: values[key] for key, lookup in lookups.items() if key in values
        })
        if "in_stock" in values:
            if values["in_stock"]:
                queryset = queryset.filter(quantity__gt=0)
            else:
                queryset = queryset.filter(quantity=0)
        if "search" in values:
            term = values["search"]
            queryset = queryset.filter(
                Q(product__name__icontains=term) | Q(model__icontains=term)
            )
        if "ordering" not in values:
            return queryset
        ordering = values["ordering"]
        column = _ORDERING[ordering.lstrip("-")]
        field = "-" + column if ordering.startswith("-") else column
        if column == "pk":
            return queryset.order_by(field)
        return queryset.order_by(field, "pk")
