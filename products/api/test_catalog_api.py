"""Catalog contract through the project URLconf and DRF TokenAuthentication."""

from decimal import Decimal

from django.urls import resolve, reverse
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from orders.tests.factories import create_buyer, create_product_info, create_shop

from .views import CategoryViewSet, ProductInfoViewSet, ShopViewSet


class CatalogAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.token, _ = Token.objects.get_or_create(user=create_buyer())
        cls.shop = create_shop(state=True)
        cls.offer = create_product_info(
            shop=cls.shop, price=Decimal("20.00"), quantity=5,
        )
        cls.category = cls.offer.product.category
        cls.empty = create_product_info(
            shop=cls.shop, price=Decimal("10.00"), quantity=0,
        )
        cls.disabled = create_product_info(shop=cls.shop, is_active=False)
        cls.hidden = create_product_info(shop=create_shop(state=False))
        cls.resources = (
            ("shop", "shops", ShopViewSet, cls.shop.pk),
            ("category", "categories", CategoryViewSet, cls.category.pk),
            ("offer", "offers", ProductInfoViewSet, cls.offer.pk),
        )

    def setUp(self):
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.token.key}")

    def test_route_names_and_actions(self):
        for name, prefix, view, pk in self.resources:
            for suffix, args, action in (("", [], "list"), (f"{pk}/", [pk], "retrieve")):
                with self.subTest(resource=name, action=action):
                    route = f"catalog:{name}-{'list' if not args else 'detail'}"
                    path = f"/api/v1/{prefix}/{suffix}"
                    self.assertEqual(reverse(route, args=args), path)
                    match = resolve(path)
                    self.assertEqual(match.view_name, route)
                    self.assertIs(match.func.cls, view)
                    self.assertEqual(match.func.actions["get"], action)

    def test_anonymous_access_denied(self):
        self.client.credentials()
        for _, prefix, _, pk in self.resources:
            for suffix in ("", f"{pk}/"):
                path = f"/api/v1/{prefix}/{suffix}"
                with self.subTest(path=path):
                    self.assertIn(self.client.get(path).status_code, (401, 403))

    def test_token_grants_list_access(self):
        for name, prefix, _, pk in self.resources:
            with self.subTest(resource=name):
                response = self.client.get(f"/api/v1/{prefix}/")
                self.assertEqual(response.status_code, 200, response.data)
                data = response.json()
                rows = data["results"] if isinstance(data, dict) else data
                self.assertIn(pk, [row["id"] for row in rows])

    def test_token_grants_detail_access(self):
        for name, prefix, _, pk in self.resources:
            with self.subTest(resource=name):
                response = self.client.get(f"/api/v1/{prefix}/{pk}/")
                self.assertEqual(response.status_code, 200, response.data)
                self.assertEqual(response.json()["id"], pk)

    def test_query_params_reach_filter_backend(self):
        response = self.client.get(
            "/api/v1/offers/", {"shop_id": self.shop.pk, "in_stock": "true"},
        )
        self.assertEqual(response.status_code, 200, response.data)
        data = response.json()
        if isinstance(data, dict):
            self.assertIsNone(data.get("next"))
            data = data["results"]
        self.assertEqual([row["id"] for row in data], [self.offer.pk])

    def test_repeated_query_key_rejected_over_http(self):
        response = self.client.get("/api/v1/offers/?shop_id=1&shop_id=2")
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("shop_id", response.json())

    def test_hidden_offers_not_found(self):
        for item in (self.disabled, self.hidden):
            with self.subTest(pk=item.pk):
                response = self.client.get(f"/api/v1/offers/{item.pk}/")
                self.assertEqual(response.status_code, 404)

    def test_catalog_is_read_only(self):
        for name, prefix, _, pk in self.resources:
            path = f"/api/v1/{prefix}/"
            for method in ("post", "put", "patch", "delete"):
                with self.subTest(resource=name, method=method):
                    url = path if method == "post" else f"{path}{pk}/"
                    response = getattr(self.client, method)(url, {}, format="json")
                    self.assertEqual(response.status_code, 405)
