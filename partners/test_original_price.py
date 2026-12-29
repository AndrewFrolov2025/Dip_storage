"""Контрольный импорт исходного прайс-листа в тестовой БД Django."""

from decimal import Decimal
from hashlib import sha256
from pathlib import Path

import yaml
from django.test import TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from orders import services, workflows
from orders.states import OrderStatus
from orders.tests.factories import create_buyer, create_contact
from products.api.views import ProductInfoViewSet
from products.models import (
    Category, Parameter, Product, ProductInfo, ProductParameter, Shop, ShopCategory,
)

from .models import PriceImport
from .price_import import import_price_file
from .test_price_import import supplier


SOURCE = Path(__file__).parent / "testdata" / "original_price.yaml"
# Git на Windows может заменить LF на CRLF при выдаче файла.
EXPECTED_SHA256_LF = "0b4090aecbc192712055b640570c3301d801bbd975419acddd3e42d15831c804"
COUNTS = {
    Shop: 1, Category: 4, ShopCategory: 4, Product: 14,
    ProductInfo: 14, Parameter: 10, ProductParameter: 47,
}


class OriginalPriceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.vendor = supplier()
        cls.buyer = create_buyer()
        cls.contact = create_contact(user=cls.buyer)
        cls.raw = SOURCE.read_bytes()
        if sha256(cls.raw.replace(b"\r\n", b"\n")).hexdigest() != EXPECTED_SHA256_LF:
            raise AssertionError("Контрольный YAML отличается от исходного файла")
        # Независимый эталон только для известного файла, не для входа API.
        cls.source = yaml.safe_load(cls.raw)
        with SOURCE.open("rb") as stream:
            cls.job = import_price_file(supplier=cls.vendor, stream=stream)
        cls.shop = Shop.objects.get(user=cls.vendor)

    def check_counts(self):
        for model, count in COUNTS.items():
            self.assertEqual(model.objects.count(), count, model.__name__)

    def test_shop_and_categories(self):
        self.assertEqual(self.shop.name, "Связной")
        self.assertTrue(self.shop.state)
        self.assertCountEqual(
            ShopCategory.objects.filter(shop=self.shop).values_list(
                "external_id", "category__name",
            ),
            [(c["id"], c["name"]) for c in self.source["categories"]],
        )
        self.check_counts()

    def check_offers(self):
        categories = dict(ShopCategory.objects.filter(shop=self.shop).values_list(
            "external_id", "category_id",
        ))
        offers = {o.external_id: o for o in ProductInfo.objects.filter(
            shop=self.shop,
        ).select_related("product")}
        self.assertCountEqual(offers, [g["id"] for g in self.source["goods"]])
        self.assertEqual(sum(o.quantity for o in offers.values()), 96)
        for row in self.source["goods"]:
            with self.subTest(external_id=row["id"]):
                offer = offers[row["id"]]
                self.assertTrue(offer.is_active)
                self.assertEqual(offer.product.name, row["name"])
                self.assertEqual(offer.product.category_id, categories[row["category"]])
                self.assertEqual(offer.model, row["model"])
                self.assertEqual(offer.price, Decimal(str(row["price"])))
                self.assertEqual(offer.price_rrc, Decimal(str(row["price_rrc"])))
                self.assertEqual(offer.quantity, row["quantity"])

    def test_offers_and_stock(self):
        self.check_offers()

    def check_parameters(self):
        actual = ProductParameter.objects.filter(product_info__shop=self.shop).values_list(
            "product_info__external_id", "parameter__name", "value",
        )
        expected = [
            (row["id"], key, str(value).lower() if isinstance(value, bool) else str(value))
            for row in self.source["goods"]
            for key, value in row["parameters"].items()
        ]
        self.assertCountEqual(actual, expected)

    def test_all_parameter_values(self):
        self.check_parameters()

    def check_job(self, job):
        job.refresh_from_db()
        self.assertEqual(job.supplier_id, self.vendor.pk)
        self.assertEqual(job.status, "succeeded")
        self.assertEqual(job.error_code, "")
        self.assertEqual(job.checksum, sha256(self.raw).hexdigest())
        self.assertEqual(job.size_bytes, len(self.raw))
        self.assertEqual((job.categories_count, job.goods_count), (4, 14))
        self.assertLessEqual(job.created_at, job.started_at)
        self.assertLessEqual(job.started_at, job.finished_at)

    def test_journal(self):
        self.assertEqual(PriceImport.objects.count(), 1)
        self.check_job(self.job)

    def test_repeat_without_duplicates(self):
        def ids():
            return {m.__name__: set(m.objects.values_list("pk", flat=True)) for m in COUNTS}

        self.check_counts()
        before = ids()
        with SOURCE.open("rb") as stream:
            second = import_price_file(supplier=self.vendor, stream=stream)
        self.assertNotEqual(second.pk, self.job.pk)
        self.assertEqual(PriceImport.objects.count(), 2)
        self.check_job(self.job)
        self.check_job(second)
        self.assertEqual(before, ids())
        self.check_counts()
        self.check_offers()
        self.check_parameters()

    def test_catalog_retrieval_for_each_offer(self):
        factory = APIRequestFactory()
        retrieve = ProductInfoViewSet.as_view({"get": "retrieve"})
        offers = ProductInfo.objects.filter(shop=self.shop)
        self.assertEqual(offers.count(), 14)
        for offer in offers:
            with self.subTest(external_id=offer.external_id):
                request = factory.get(f"/api/v1/offers/{offer.pk}/")
                force_authenticate(request, user=self.buyer)
                response = retrieve(request, pk=offer.pk)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data["id"], offer.pk)
                self.assertTrue(response.data["is_available"])

    def test_checkout_and_cancel(self):
        offers = ProductInfo.objects.filter(shop=self.shop)
        before = dict(offers.values_list("external_id", "quantity"))
        purchase = {4216292: 1, 1235464569: 2}
        for key, units in purchase.items():
            offer = offers.get(external_id=key)
            services.add_item(user=self.buyer, product_info_id=offer.pk, quantity=units)
        self.assertEqual(dict(offers.values_list("external_id", "quantity")), before)
        order = services.checkout(user=self.buyer, contact_id=self.contact.pk)
        self.assertEqual(order.status, OrderStatus.NEW)
        self.assertEqual(order.total_amount, Decimal("113000.00"))
        part = order.supplier_orders.get()
        self.assertEqual(part.shop_id, self.shop.pk)
        self.assertEqual(part.total_amount, order.total_amount)
        self.assertEqual(dict(offers.values_list("external_id", "quantity")), {
            key: qty - purchase.get(key, 0) for key, qty in before.items()
        })
        workflows.cancel_order(order_id=order.pk, actor=self.buyer)
        self.assertEqual(dict(offers.values_list("external_id", "quantity")), before)
