from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from products.models import (
    Category, Parameter, Product, ProductInfo, ProductParameter, Shop, ShopCategory,
)

from .models import PriceImport
from .price_import import ImportConflict, import_price, import_price_file
from .price_input import prepare_price
from .price_validation import PriceValidationError


PRICE = b"""shop: Store
categories:
  - {id: 1, name: Books}
goods:
  - id: 21
    category: 1
    name: Django
    model: book
    price: 250
    price_rrc: 350
    quantity: 3
    parameters: {language: RU, pages: 500}
"""
SECOND = b"""  - id: 22
    category: 1
    name: Python
    price: 150
    quantity: 2
    parameters: {language: EN}
"""


def supplier(email="store@example.com"):
    return get_user_model().objects.create(email=email, type="shop", is_active=True)


class CatalogImportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = supplier()

    def load(self, content=PRICE):
        return import_price(supplier=self.user, content=content)

    def test_create(self):
        job = self.load()
        job.refresh_from_db()
        self.assertEqual(job.status, "succeeded")
        self.assertEqual(job.checksum, prepare_price(PRICE).checksum)
        self.assertEqual(job.goods_count, 1)
        offer = ProductInfo.objects.get(external_id=21)
        self.assertEqual(offer.shop.user, self.user)
        self.assertEqual(offer.product.category, ShopCategory.objects.get(external_id=1).category)
        self.assertEqual(offer.model, "book")
        self.assertEqual(offer.price_rrc, Decimal("350"))
        self.assertEqual(offer.parameters.get(parameter__name="pages").value, "500")

    def test_repeat_via_file(self):
        self.load()
        stream = BytesIO(PRICE)
        old = ProductInfo.objects.get()
        import_price_file(supplier=self.user, stream=stream)
        self.assertFalse(stream.closed)
        for model in (Shop, Category, ShopCategory, Product, ProductInfo):
            self.assertEqual(model.objects.count(), 1)
        self.assertEqual(ProductInfo.objects.get().updated_at, old.updated_at)
        self.assertEqual(Parameter.objects.count(), 2)
        self.assertEqual(ProductParameter.objects.count(), 2)
        self.assertEqual(PriceImport.objects.count(), 2)

    def test_update_in_place(self):
        self.load()
        offer = ProductInfo.objects.get()
        self.load(PRICE.replace(b"250", b"225.55").replace(b"quantity: 3", b"quantity: 0")
                  .replace(b"    price_rrc: 350", b"").replace(b"    model: book", b""))
        offer.refresh_from_db()
        self.assertEqual(offer.quantity, 0)
        self.assertEqual(offer.price, Decimal("225.55"))
        self.assertEqual(offer.model, "")
        self.assertIsNone(offer.price_rrc)

    def test_replace_parameters(self):
        self.load()
        lang = ProductParameter.objects.get(parameter__name="language")
        self.load(PRICE.replace(b"RU, pages: 500", b"EN, year: 2025"))
        lang.refresh_from_db()
        self.assertEqual(lang.value, "EN")
        self.assertFalse(ProductParameter.objects.filter(parameter__name="pages").exists())
        self.assertEqual(ProductParameter.objects.get(parameter__name="year").value, "2025")
        self.load(PRICE.replace(b"language: RU, pages: 500", b""))
        self.assertFalse(ProductParameter.objects.exists())

    def test_missing_offer_unchanged(self):
        self.load(PRICE + SECOND)
        self.load()
        other = ProductInfo.objects.get(external_id=22)
        self.assertEqual(other.quantity, 2)
        self.assertTrue(other.is_active)
        self.assertEqual(other.parameters.get().value, "EN")

    def test_no_implicit_activation(self):
        self.load()
        Shop.objects.update(state=False, url="https://example.com/")
        ProductInfo.objects.update(is_active=False)
        self.load(PRICE.replace(b"Store", b"New").replace(b"250", b"275"))
        shop = Shop.objects.get()
        self.assertEqual(shop.name, "New")
        self.assertEqual(shop.url, "https://example.com/")
        self.assertFalse(shop.state)
        self.assertFalse(ProductInfo.objects.get().is_active)

    def test_supplier_isolation(self):
        self.load()
        other = supplier("second@example.com")
        import_price(supplier=other, content=PRICE)
        self.assertEqual(Product.objects.count(), 1)
        self.load(PRICE.replace(b"Django", b"Cooking").replace(b"250", b"180"))
        old = ProductInfo.objects.get(shop__user=other)
        self.assertEqual(old.product.name, "Django")
        self.assertEqual(old.price, 250)
        self.assertEqual(ProductInfo.objects.get(shop__user=self.user).product.name, "Cooking")

    def test_category_conflict(self):
        self.load()
        for data in (PRICE.replace(b"Books", b"Other"), PRICE.replace(b"id: 1", b"id: 8")
                     .replace(b"category: 1", b"category: 8")):
            with self.assertRaisesMessage(ImportConflict, "category_conflict"):
                self.load(data)
        self.assertEqual(Category.objects.get().name, "Books")
        self.assertEqual(ShopCategory.objects.get().external_id, 1)

    def test_ambiguous_match(self):
        cat = Category.objects.create(name="Books")
        for _ in range(2):
            Product.objects.create(name="Django", category=cat)
        with self.assertRaisesMessage(ImportConflict, "ambiguous_product"):
            self.load()
        self.assertFalse(Shop.objects.exists())

    def test_supplier_checked_against_database(self):
        for fields in (dict(is_active=False), dict(is_active=True, type="buyer")):
            get_user_model().objects.filter(pk=self.user.pk).update(**fields)
            with self.assertRaises(PermissionDenied):
                self.load()
        self.assertFalse(PriceImport.objects.exists())

    def test_reject_invalid_reference_before_registration(self):
        with self.assertRaises(PriceValidationError):
            self.load(PRICE.replace(b"category: 1", b"category: 8"))
        self.assertFalse(PriceImport.objects.exists())
        self.assertFalse(Shop.objects.exists())

    def test_existing_running_job(self):
        active = PriceImport.register(supplier=self.user, price=prepare_price(PRICE))
        active.start()
        with self.assertRaisesMessage(ImportConflict, "import_in_progress"):
            self.load()
        active.refresh_from_db()
        self.assertEqual(active.status, "running")
        self.assertEqual(PriceImport.objects.get(status="failed").error_code, "import_in_progress")
        self.assertFalse(Shop.objects.exists())

    def test_conflicting_stock_change(self):
        self.load()
        original = PriceImport.start

        def start(job):
            original(job)
            ProductInfo.objects.update(quantity=1, updated_at=timezone.now())

        with patch.object(PriceImport, "start", start):
            with self.assertRaisesMessage(ImportConflict, "offer_changed"):
                self.load()
        self.assertEqual(ProductInfo.objects.get().quantity, 1)


class ImportRollbackTests(TransactionTestCase):
    def test_rollback_new_catalog_in_autocommit(self):
        user = supplier()
        with patch.object(PriceImport, "succeed", side_effect=IntegrityError("private")):
            with self.assertRaises(IntegrityError):
                import_price(supplier=user, content=PRICE)
        job = PriceImport.objects.get()
        self.assertEqual((job.status, job.error_code), ("failed", "integrity_error"))
        for model in (Shop, ShopCategory, Category, Product, ProductInfo, Parameter, ProductParameter):
            self.assertFalse(model.objects.exists())

    def test_rollback_changes_and_success_status(self):
        user = supplier()
        import_price(supplier=user, content=PRICE)
        original = PriceImport.succeed

        def stop(job):
            original(job)
            raise RuntimeError("private")

        content = PRICE.replace(b"Store", b"New").replace(b"250", b"190").replace(b"RU", b"FR")
        with patch.object(PriceImport, "succeed", stop), self.assertRaises(RuntimeError):
            import_price(supplier=user, content=content)
        self.assertEqual(Shop.objects.get().name, "Store")
        self.assertEqual(ProductInfo.objects.get().price, 250)
        self.assertEqual(ProductParameter.objects.get(parameter__name="language").value, "RU")
        self.assertEqual(PriceImport.objects.get(status="failed").error_code, "import_error")
