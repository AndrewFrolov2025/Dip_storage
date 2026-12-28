"""Direct catalog view tests, independent of URL registration."""

from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIRequestFactory, force_authenticate

from orders.tests.factories import create_buyer, create_product_info, create_shop
from products.api.views import CategoryViewSet, ProductInfoViewSet, ShopViewSet


class CatalogViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.buyer = create_buyer()
        cls.shop = create_shop(state=True)
        cls.closed = create_shop(state=False)
        cls.offer = create_product_info(shop=cls.shop, quantity=5)
        cls.empty = create_product_info(shop=cls.shop, quantity=0)
        cls.disabled = create_product_info(shop=cls.shop, is_active=False)
        cls.hidden = create_product_info(shop=cls.closed)

    def setUp(self):
        self.factory = APIRequestFactory()

    def get_response(self, view, pk=None, *, anonymous=False):
        request = self.factory.get("/")
        if not anonymous:
            force_authenticate(request, user=self.buyer)
        if pk is None:
            return view.as_view({"get": "list"})(request)
        return view.as_view({"get": "retrieve"})(request, pk=pk)

    def test_anonymous_access_denied(self):
        for view in (ShopViewSet, CategoryViewSet, ProductInfoViewSet):
            with self.subTest(view=view.__name__):
                response = self.get_response(view, anonymous=True)
                self.assertIn(response.status_code, (401, 403))

    def test_offer_list_visibility(self):
        response = self.get_response(ProductInfoViewSet)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        rows = response.data
        if isinstance(rows, dict):
            rows = rows["results"]
        ids = [row["id"] for row in rows]
        self.assertIn(self.offer.pk, ids)
        self.assertNotIn(self.disabled.pk, ids)
        self.assertNotIn(self.hidden.pk, ids)
        self.assertCountEqual(
            ProductInfoViewSet().get_queryset().values_list("pk", flat=True),
            [self.offer.pk, self.empty.pk],
        )

    def test_empty_offer_is_visible_but_unavailable(self):
        response = self.get_response(ProductInfoViewSet, self.empty.pk)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIs(response.data["is_available"], False)

    def test_hidden_offers_cannot_be_retrieved_by_id(self):
        for offer in (self.disabled, self.hidden):
            with self.subTest(pk=offer.pk):
                response = self.get_response(ProductInfoViewSet, offer.pk)
                self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_shop_visibility(self):
        self.assertEqual(self.get_response(ShopViewSet, self.shop.pk).status_code, 200)
        self.assertEqual(self.get_response(ShopViewSet, self.closed.pk).status_code, 404)

    def test_category_visibility(self):
        for offer, expected in (
            (self.offer, 200), (self.empty, 200), (self.disabled, 404), (self.hidden, 404),
        ):
            with self.subTest(pk=offer.pk):
                response = self.get_response(CategoryViewSet, offer.product.category_id)
                self.assertEqual(response.status_code, expected)

    def test_shared_category_is_not_duplicated(self):
        create_product_info(shop=create_shop(state=True), product=self.offer.product)
        category_id = self.offer.product.category_id
        queryset = CategoryViewSet().get_queryset().filter(pk=category_id)
        self.assertEqual(queryset.count(), 1)

    def test_write_actions_are_absent(self):
        for view in (ShopViewSet, CategoryViewSet, ProductInfoViewSet):
            for action in ("create", "update", "partial_update", "destroy"):
                with self.subTest(view=view.__name__, action=action):
                    self.assertFalse(hasattr(view, action))
