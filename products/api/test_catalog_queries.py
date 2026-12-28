"""SQL budgets for the routed catalog views, including JSON rendering."""

import json
from decimal import Decimal

from django.test import TestCase
from django.urls import resolve, reverse
from rest_framework.pagination import PageNumberPagination
from rest_framework.test import APIRequestFactory, force_authenticate

from orders.tests.factories import create_buyer, create_product_info, create_shop
from products.models import Parameter


class FivePerPage(PageNumberPagination):
    page_size = 5
    page_size_query_param = None


class CatalogQueryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.buyer = create_buyer()
        cls.offers = []
        code = Parameter.objects.create(name="Код серии")
        color = Parameter.objects.create(name="Цвет корпуса")
        for number in range(1, 9):
            offer = create_product_info(
                shop=create_shop(state=True),
                price=Decimal(100 * number),
                quantity=0 if number == 6 else 3,
                model=f"BATCH-{number}",
            )
            offer.parameters.create(parameter=code, value=offer.model)
            offer.parameters.create(parameter=color, value="Синий")
            cls.offers.append(offer)

    def get_json(self, route, budget, *, pk=None, params=None, pagination=None):
        # Use the registered action and view class without mutating global settings.
        url = reverse(f"catalog:{route}", args=() if pk is None else (pk,))
        match = resolve(url)
        callback = match.func
        options = {**callback.initkwargs, "pagination_class": pagination}
        view = callback.cls.as_view(callback.actions.copy(), **options)
        request = APIRequestFactory().get(url, params or {}, HTTP_ACCEPT="application/json")
        force_authenticate(request, user=self.buyer)
        with self.assertNumQueries(budget):
            response = view(request, *match.args, **match.kwargs)
            response.render()
            self.assertEqual(response.status_code, 200, response.content)
            return json.loads(response.content)

    def assert_offers(self, rows, expected):
        self.assertEqual([row["id"] for row in rows], [obj.pk for obj in expected])
        for row, obj in zip(rows, expected):
            self.assertEqual(row["shop"]["id"], obj.shop_id)
            self.assertEqual(row["product"]["id"], obj.product_id)
            self.assertEqual(row["product"]["category"]["id"], obj.product.category_id)
            self.assertCountEqual(row["parameters"], [
                {"name": "Код серии", "value": obj.model},
                {"name": "Цвет корпуса", "value": "Синий"},
            ])

    def test_one_and_eight_offers_use_two_queries(self):
        for size, params in ((1, {"shop_id": self.offers[0].shop_id}), (8, {})):
            with self.subTest(size=size):
                rows = self.get_json("offer-list", 2, params=params)
                self.assert_offers(rows, self.offers[:size])

    def test_offer_detail_uses_two_queries(self):
        offer = self.offers[-1]
        row = self.get_json("offer-detail", 2, pk=offer.pk)
        self.assert_offers([row], [offer])

    def test_filtered_sorted_offers_use_two_queries(self):
        params = {
            "search": "BATCH-", "min_price": "400", "max_price": "700",
            "in_stock": "true", "ordering": "-price",
        }
        rows = self.get_json("offer-list", 2, params=params)
        self.assert_offers(rows, [self.offers[i] for i in (6, 4, 3)])

    def test_empty_offer_list_skips_prefetch(self):
        rows = self.get_json("offer-list", 1, params={"min_price": "900"})
        self.assertEqual(rows, [])

    def test_each_page_uses_three_queries_including_count(self):
        for page, expected in ((1, self.offers[:5]), (2, self.offers[5:])):
            with self.subTest(page=page):
                data = self.get_json(
                    "offer-list", 3, params={"page": page}, pagination=FivePerPage,
                )
                self.assertEqual(data["count"], 8)
                self.assert_offers(data["results"], expected)

    def test_shops_use_one_query(self):
        rows = self.get_json("shop-list", 1)
        self.assertCountEqual(
            [row["id"] for row in rows], [obj.shop_id for obj in self.offers],
        )

    def test_categories_use_one_query(self):
        rows = self.get_json("category-list", 1)
        self.assertCountEqual(
            [row["id"] for row in rows],
            [obj.product.category_id for obj in self.offers],
        )
