"""Direct DRF tests of offer query parameters, without URL registration."""

from decimal import Decimal

from django.test import TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from orders.tests.factories import (
    create_buyer,
    create_product,
    create_product_info,
    create_shop,
)
from products.api.views import ProductInfoViewSet


class OfferFilterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = create_buyer()
        first = create_shop(state=True)
        second = create_shop(state=True)
        phone = create_product(name="Alpha Phone")
        cls.a = create_product_info(
            shop=first, product=phone, model="ZX-11", quantity=4, price=Decimal("20.50"),
        )
        cls.b = create_product_info(
            shop=second, product=phone, model="ZX-12", quantity=0, price=Decimal("12.99"),
        )
        cls.c = create_product_info(
            shop=first, product=create_product(name="Beta Pad"), model="PX-23",
            quantity=7, price=Decimal("20.50"),
        )
        create_product_info(shop=first, is_active=False, model="ZX-13", quantity=2)
        create_product_info(shop=create_shop(state=False), model="ZX-14", quantity=2)

    def fetch(self, params, pk=None):
        request = APIRequestFactory().get("/", params)
        force_authenticate(request, user=self.user)
        action = "list" if pk is None else "retrieve"
        view = ProductInfoViewSet.as_view({"get": action}, pagination_class=None)
        return view(request, **({} if pk is None else {"pk": pk}))

    def check_rows(self, expected, **params):
        result = self.fetch(params)
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual([row["id"] for row in result.data], [obj.pk for obj in expected])

    def test_default_visibility_and_order(self):
        self.check_rows([self.a, self.b, self.c])

    def test_shop(self):
        self.check_rows([self.a, self.c], shop_id=self.a.shop_id)

    def test_category(self):
        self.check_rows([self.a, self.b], category_id=self.a.product.category_id)

    def test_inclusive_price_range(self):
        self.check_rows([self.a, self.c], min_price="20.50", max_price="20.50")
        self.check_rows([self.b], max_price="12.99")
        self.check_rows([self.a, self.c], min_price="13")

    def test_stock(self):
        self.check_rows([self.a, self.c], in_stock="true")
        self.check_rows([self.b], in_stock="false")

    def test_search_name(self):
        self.check_rows([self.a, self.b], search="  pHonE  ")

    def test_search_model_and_visibility(self):
        self.check_rows([self.a, self.b], search="zx-")

    def test_combination(self):
        self.check_rows(
            [self.a], shop_id=self.a.shop_id, category_id=self.a.product.category_id,
            min_price="10", max_price="25", search="ZX", in_stock="true", ordering="-price",
        )

    def test_empty_result(self):
        self.check_rows([], shop_id=self.b.shop_id, in_stock="true")

    def test_price_order_and_tie_break(self):
        self.check_rows([self.b, self.a, self.c], ordering="price")
        self.check_rows([self.a, self.c, self.b], ordering="-price")

    def test_other_ordering(self):
        self.check_rows([self.c, self.a, self.b], ordering="-name")
        self.check_rows([self.b, self.a, self.c], ordering="quantity")
        self.check_rows([self.c, self.a, self.b], ordering="model")
        self.check_rows([self.c, self.b, self.a], ordering="-id")

    def test_invalid_values(self):
        for key, value in (
            ("shop_id", "0"), ("category_id", "abc"), ("min_price", "-1"),
            ("max_price", "NaN"), ("in_stock", "maybe"), ("search", "   "),
            ("ordering", "shop__user"), ("shop_id", [1, 2]),
        ):
            with self.subTest(key=key, value=value):
                result = self.fetch({key: value})
                self.assertEqual(result.status_code, 400)
                self.assertIn(key, result.data)

    def test_inverted_range(self):
        result = self.fetch({"min_price": "21", "max_price": "20"})
        self.assertEqual(result.status_code, 400)
        self.assertIn("max_price", result.data)

    def test_detail_ignores_list_filters(self):
        result = self.fetch({"in_stock": "true"}, pk=self.b.pk)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.data["id"], self.b.pk)
