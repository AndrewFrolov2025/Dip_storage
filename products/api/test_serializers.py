"""Tests for read-only catalog serializers and their query budget."""

from decimal import Decimal

from django.test import TestCase

from orders.tests.factories import create_product_info
from products.api.serializers import (
    CategorySerializer,
    ProductInfoSerializer,
    ProductParameterSerializer,
    ProductSerializer,
    ShopSerializer,
)
from products.models import Parameter, ProductInfo
from products.selectors import with_product_parameters


def add_parameter(offer, name, value):
    parameter, _ = Parameter.objects.get_or_create(name=name)
    return offer.parameters.create(parameter=parameter, value=value)


def catalog_queryset(*offers):
    queryset = (
        ProductInfo.objects.filter(pk__in=[offer.pk for offer in offers])
        .select_related("product__category", "shop")
        .order_by("pk")
    )
    return with_product_parameters(queryset)


class CatalogSerializerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.offer = create_product_info(
            price=Decimal("1234.50"),
            price_rrc=Decimal("1500.00"),
            quantity=7,
        )

    def test_all_fields_are_read_only(self):
        for serializer_class in (
            CategorySerializer,
            ShopSerializer,
            ProductSerializer,
            ProductParameterSerializer,
            ProductInfoSerializer,
        ):
            with self.subTest(serializer=serializer_class.__name__):
                fields = serializer_class().fields
                self.assertTrue(fields)
                self.assertEqual(
                    [name for name, field in fields.items() if not field.read_only],
                    [],
                )

    def test_shop_exposes_only_public_fields(self):
        shop = self.offer.shop
        self.assertEqual(
            ShopSerializer(shop).data,
            {"id": shop.pk, "name": shop.name, "url": shop.url, "state": True},
        )

    def test_category(self):
        category = self.offer.product.category
        self.assertEqual(
            CategorySerializer(category).data,
            {"id": category.pk, "name": category.name},
        )

    def test_product_includes_category(self):
        product = self.offer.product
        category = product.category
        self.assertEqual(
            ProductSerializer(product).data,
            {
                "id": product.pk,
                "name": product.name,
                "category": {"id": category.pk, "name": category.name},
            },
        )

    def test_parameter_uses_name_not_id(self):
        item = add_parameter(self.offer, "Цвет", "Чёрный")
        self.assertEqual(
            ProductParameterSerializer(item).data,
            {"name": "Цвет", "value": "Чёрный"},
        )

    def test_offer_public_fields_and_identifiers(self):
        offer = self.offer
        data = ProductInfoSerializer(offer).data
        self.assertEqual(
            set(data),
            {
                "id", "external_id", "model", "quantity", "price", "price_rrc",
                "is_available", "product", "shop", "parameters",
            },
        )
        self.assertEqual(data["id"], offer.pk)
        self.assertEqual(data["external_id"], offer.external_id)
        self.assertEqual(data["model"], offer.model)

    def test_nested_shop_does_not_expose_supplier(self):
        data = ProductInfoSerializer(self.offer).data["shop"]
        self.assertEqual(set(data), {"id", "name", "url", "state"})
        self.assertEqual(data, ShopSerializer(self.offer.shop).data)

    def test_nested_product_and_category(self):
        product = self.offer.product
        data = ProductInfoSerializer(self.offer).data["product"]
        self.assertEqual(data, ProductSerializer(product).data)
        self.assertEqual(data["category"]["id"], product.category_id)

    def test_no_parameters_returns_empty_list(self):
        self.assertEqual(ProductInfoSerializer(self.offer).data["parameters"], [])

    def test_prefetched_parameters_follow_primary_key_order(self):
        add_parameter(self.offer, "Цвет", "Чёрный")
        add_parameter(self.offer, "Вес", "250 г")
        offer = catalog_queryset(self.offer).get()
        self.assertEqual(
            ProductInfoSerializer(offer).data["parameters"],
            [
                {"name": "Цвет", "value": "Чёрный"},
                {"name": "Вес", "value": "250 г"},
            ],
        )

    def test_prices_are_decimal_strings_with_two_places(self):
        data = ProductInfoSerializer(self.offer).data
        self.assertEqual(data["price"], "1234.50")
        self.assertEqual(data["price_rrc"], "1500.00")

    def test_missing_recommended_price_returns_null(self):
        offer = create_product_info(price_rrc=None)
        self.assertIsNone(ProductInfoSerializer(offer).data["price_rrc"])

    def test_in_stock_offer(self):
        data = ProductInfoSerializer(self.offer).data
        self.assertEqual(data["quantity"], 7)
        self.assertIs(data["is_available"], True)

    def test_zero_stock_offer(self):
        offer = create_product_info(quantity=0)
        data = ProductInfoSerializer(offer).data
        self.assertEqual(data["quantity"], 0)
        self.assertIs(data["is_available"], False)

    def test_same_product_in_two_shops_keeps_distinct_offers(self):
        first = self.offer
        second = create_product_info(product=first.product, price=Decimal("999.99"))
        self.assertNotEqual(first.shop_id, second.shop_id)
        data = ProductInfoSerializer(catalog_queryset(first, second), many=True).data
        self.assertEqual([row["id"] for row in data], [first.pk, second.pk])
        self.assertEqual([row["product"]["id"] for row in data], [first.product_id] * 2)
        self.assertEqual([row["shop"]["id"] for row in data], [first.shop_id, second.shop_id])
        self.assertEqual([row["price"] for row in data], ["1234.50", "999.99"])

    def test_query_count_is_constant_for_one_and_five_offers(self):
        offers = [self.offer] + [create_product_info() for _ in range(4)]
        for index, offer in enumerate(offers):
            add_parameter(offer, "Код", str(index))
        for size in (1, 5):
            with self.subTest(size=size):
                with self.assertNumQueries(2):
                    queryset = catalog_queryset(*offers[:size])
                    data = ProductInfoSerializer(queryset, many=True).data
                self.assertEqual(len(data), size)
                for index, row in enumerate(data):
                    self.assertEqual(
                        row["parameters"], [{"name": "Код", "value": str(index)}]
                    )

    def test_serializing_loaded_offers_needs_no_more_queries(self):
        add_parameter(self.offer, "Цвет", "Белый")
        offers = list(catalog_queryset(self.offer))
        self.assertEqual(len(offers), 1)
        with self.assertNumQueries(0):
            data = ProductInfoSerializer(offers, many=True).data
        self.assertEqual(data[0]["parameters"], [{"name": "Цвет", "value": "Белый"}])
