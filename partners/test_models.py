from datetime import timedelta
from hashlib import sha256

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.utils import timezone

from .models import PriceImport
from .price_input import prepare_price
from .price_yaml import MAX_YAML_SIZE_BYTES
from .states import PriceImportStateError


CONTENT = b"""shop: Store
categories:
  - {id: 1, name: Books}
goods:
  - id: 21
    category: 1
    name: Django
    price: 250
    quantity: 3
    parameters: {language: RU}
"""


class PriceImportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.supplier = get_user_model().objects.create(email="store@example.com", type="shop")
        cls.price = prepare_price(CONTENT)

    def register(self, supplier=None):
        return PriceImport.register(supplier=supplier or self.supplier, price=self.price)

    def test_register_before_shop_exists(self):
        job = self.register()
        job.full_clean()
        self.assertEqual(job.status, "pending")
        self.assertEqual(job.supplier_id, self.supplier.pk)
        self.assertEqual(job.checksum, sha256(CONTENT).hexdigest())
        self.assertEqual(job.size_bytes, len(CONTENT))
        self.assertEqual((job.categories_count, job.goods_count), (1, 1))
        self.assertIsNone(job.started_at)
        self.assertIsNone(job.finished_at)
        self.assertEqual(job.error_code, "")

    def test_buyer_rejected(self):
        buyer = get_user_model().objects.create(email="buyer@example.com", type="buyer")
        with self.assertRaises(ValidationError):
            self.register(buyer)
        self.assertFalse(PriceImport.objects.exists())

    def test_unsaved_supplier_rejected(self):
        with self.assertRaises(ValidationError):
            self.register(get_user_model()(type="shop"))

    def test_protect_supplier(self):
        self.register()
        with self.assertRaises(ProtectedError):
            self.supplier.delete()

    def test_success(self):
        job = self.register()
        job.start()
        job.refresh_from_db()
        self.assertEqual(job.status, "running")
        self.assertIsNone(job.finished_at)
        job.succeed()
        job.refresh_from_db()
        self.assertEqual(job.status, "succeeded")
        self.assertLessEqual(job.created_at, job.started_at)
        self.assertLessEqual(job.started_at, job.finished_at)
        self.assertEqual(job.error_code, "")

    def test_failed_before_start(self):
        job = self.register()
        job.fail(error_code="source_missing")
        job.refresh_from_db()
        self.assertIsNone(job.started_at)
        self.assertIsNotNone(job.finished_at)
        self.assertEqual(job.status, "failed")

    def test_failed_after_start(self):
        job = self.register()
        job.start()
        job.fail(error_code="invalid_category")
        job.refresh_from_db()
        self.assertEqual(job.error_code, "invalid_category")
        self.assertLessEqual(job.started_at, job.finished_at)
        with self.assertRaises(PriceImportStateError):
            job.succeed()

    def test_error_code_not_exception_text(self):
        job = self.register()
        for code in ("", None, "SQL error", "raw\n", "a" * 65, "123"):
            with self.subTest(code=code), self.assertRaises(ValidationError):
                job.fail(error_code=code)
        job.refresh_from_db()
        self.assertEqual(job.status, "pending")

    def test_unsaved_job_rejected(self):
        with self.assertRaises(PriceImportStateError):
            PriceImport().start()

    def test_cannot_skip_start(self):
        job = self.register()
        with self.assertRaises(PriceImportStateError):
            job.succeed()

    def test_stale_worker_cannot_overwrite_result(self):
        job = self.register()
        job.start()
        stale = PriceImport.objects.get(pk=job.pk)
        job.succeed()
        with self.assertRaises(PriceImportStateError):
            stale.fail(error_code="timeout")
        stale.refresh_from_db()
        self.assertEqual(stale.status, "succeeded")

    def test_only_one_running_per_supplier(self):
        first = self.register()
        second = self.register()
        first.start()
        with self.assertRaises(IntegrityError), transaction.atomic():
            second.start()
        self.assertEqual(second.status, "pending")
        first.succeed()
        second.start()
        self.assertEqual(second.status, "running")

    def test_other_supplier_can_start(self):
        other = get_user_model().objects.create(email="other@example.com", type="shop")
        self.register().start()
        self.register(other).start()
        self.assertEqual(PriceImport.objects.filter(status="running").count(), 2)

    def test_invalid_source_rejected_in_database(self):
        job = self.register()
        for changes in ({"size_bytes": 0}, {"size_bytes": MAX_YAML_SIZE_BYTES + 1},
                        {"checksum": "x" * 64}, {"checksum": "abc"}):
            with self.subTest(changes=changes), self.assertRaises(IntegrityError), transaction.atomic():
                PriceImport.objects.filter(pk=job.pk).update(**changes)

    def test_invalid_state_rejected_in_database(self):
        job = self.register()
        now = timezone.now()
        for changes in (
            {"status": "other"}, {"status": "running"}, {"finished_at": now},
            {"status": "failed", "finished_at": now}, {"error_code": "oops"},
            {"status": "succeeded", "finished_at": now},
            {"status": "running", "started_at": job.created_at - timedelta(seconds=1)},
            {"status": "succeeded", "started_at": now + timedelta(seconds=1), "finished_at": now},
        ):
            with self.subTest(changes=changes), self.assertRaises(IntegrityError), transaction.atomic():
                PriceImport.objects.filter(pk=job.pk).update(**changes)
