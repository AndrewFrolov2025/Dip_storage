"""Проверки HTTP-контракта через корневой URLconf и тестовую БД."""

from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from products.models import ProductInfo, Shop

from ..models import PriceImport
from ..price_input import prepare_price
from ..price_yaml import MAX_YAML_SIZE_BYTES, PriceYamlSizeError
from ..test_price_import import PRICE, supplier


def upload(content=PRICE, name="price.yaml"):
    return SimpleUploadedFile(name, content, content_type="application/octet-stream")


class PriceImportAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.vendor = supplier()
        cls.other = supplier("other@example.com")
        cls.buyer = get_user_model().objects.create(
            email="buyer@example.com", type="buyer", is_active=True,
        )
        cls.token = Token.objects.create(user=cls.vendor)
        cls.url = reverse("partners:price-import-create")

    def setUp(self):
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.token.key}")

    def send(self, content=PRICE, name="price.yaml"):
        return self.client.post(self.url, {"file": upload(content, name)}, format="multipart")

    def pending(self):
        return PriceImport.register(supplier=self.vendor, price=prepare_price(PRICE))

    def assert_empty(self):
        self.assertFalse(PriceImport.objects.exists())
        self.assertFalse(Shop.objects.exists())
        self.assertFalse(ProductInfo.objects.exists())

    def test_create_and_read_by_token(self):
        self.assertEqual(self.url, "/api/v1/partners/price-imports/")
        response = self.send()
        self.assertEqual(response.status_code, 201, response.data)
        job = PriceImport.objects.get()
        self.assertEqual(job.supplier_id, self.vendor.pk)
        self.assertEqual(response["Location"], f"{self.url}{job.pk}/")
        self.assertEqual(response.data["status"], "succeeded")
        self.assertEqual(response.data["id"], job.pk)
        self.assertEqual(response.data["size_bytes"], len(PRICE))
        self.assertEqual(response.data["goods_count"], 1)
        self.assertEqual(response.data["categories_count"], 1)
        self.assertEqual(ProductInfo.objects.get().quantity, 3)
        detail = self.client.get(response["Location"])
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json(), response.json())
        self.assertEqual(set(detail.data), {
            "id", "status", "size_bytes", "categories_count", "goods_count",
            "error_code", "created_at", "started_at", "finished_at",
        })

    def test_original_yaml(self):
        source = Path(__file__).resolve().parents[1] / "testdata" / "original_price.yaml"
        response = self.send(source.read_bytes(), "PRICE.YML")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["categories_count"], 4)
        self.assertEqual(response.data["goods_count"], 14)
        self.assertEqual(ProductInfo.objects.count(), 14)

    def test_repeated_import_updates_offer(self):
        self.assertEqual(self.send().status_code, 201)
        response = self.send(PRICE.replace(b"quantity: 3", b"quantity: 5"))
        self.assertEqual(response.status_code, 201)
        self.assertEqual(PriceImport.objects.count(), 2)
        self.assertEqual(ProductInfo.objects.get().quantity, 5)

    def test_anonymous(self):
        self.client.credentials()
        self.assertEqual(self.send().status_code, 401)
        self.assertEqual(self.client.get(self.url + "1/").status_code, 401)
        self.assert_empty()

    def test_buyer(self):
        self.client.force_authenticate(self.buyer)
        self.assertEqual(self.send().status_code, 403)
        self.assertEqual(self.client.get(self.url + "1/").status_code, 403)
        self.assert_empty()

    def test_inactive_token(self):
        get_user_model().objects.filter(pk=self.vendor.pk).update(is_active=False)
        self.assertEqual(self.send().status_code, 401)
        self.assert_empty()

    def test_other_supplier_cannot_read(self):
        job = self.pending()
        self.client.force_authenticate(self.other)
        foreign = self.client.get(f"{self.url}{job.pk}/")
        missing = self.client.get(f"{self.url}{job.pk + 1}/")
        self.assertEqual(foreign.status_code, 404)
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(foreign.json(), missing.json())

    def test_journal_states(self):
        job = self.pending()
        url = f"{self.url}{job.pk}/"
        self.assertEqual(self.client.get(url).data["status"], "pending")
        job.start()
        self.assertEqual(self.client.get(url).data["status"], "running")
        job.fail(error_code="offer_changed")
        data = self.client.get(url).data
        self.assertEqual(data["status"], "failed")
        self.assertEqual(data["error_code"], "offer_changed")

    def test_methods(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        url = f"{self.url}{self.pending().pk}/"
        for method in ("post", "patch", "put", "delete"):
            with self.subTest(method=method):
                self.assertEqual(getattr(self.client, method)(url).status_code, 405)
        self.assertEqual(PriceImport.objects.get().status, "pending")

    def test_multipart_contract(self):
        for data in (
            {}, {"file": upload(b"")}, {"file": upload(name="price.txt")},
            {"file": [upload(), upload()]}, {"file": "not a file"},
            {"file": upload(), "supplier": self.other.pk},
        ):
            response = self.client.post(self.url, data, format="multipart")
            self.assertEqual(response.status_code, 400, response.data)
        self.assert_empty()

    def test_no_json_or_url(self):
        result = self.client.post(self.url, {"url": "https://example.org"}, format="json")
        self.assertEqual(result.status_code, 415)
        self.assert_empty()

    def test_invalid_yaml(self):
        response = self.send(b"shop: [private-example")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "invalid_yaml")
        self.assertNotIn(b"private-example", response.content)
        self.assert_empty()

    def test_invalid_price(self):
        response = self.send(PRICE.replace(b"quantity: 3", b"quantity: -1"))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "invalid_price")
        self.assert_empty()

    def test_oversized(self):
        response = self.send(b"a" * (MAX_YAML_SIZE_BYTES + 1))
        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.data["code"], "price_too_large")
        self.assert_empty()

    def test_stream_overflow(self):
        with patch("partners.api.views.import_price_file", side_effect=PriceYamlSizeError):
            self.assertEqual(self.send().status_code, 413)
        self.assert_empty()

    def test_concurrent_import(self):
        active = self.pending()
        active.start()
        result = self.send()
        self.assertEqual(result.status_code, 409)
        self.assertEqual(result.data["code"], "import_in_progress")
        active.refresh_from_db()
        self.assertEqual(active.status, "running")
        failed = PriceImport.objects.get(status="failed")
        self.assertEqual(failed.error_code, "import_in_progress")
        self.assertFalse(Shop.objects.exists())
