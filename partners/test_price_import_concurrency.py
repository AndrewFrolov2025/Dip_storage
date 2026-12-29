"""Конкурентные импорты: реальные транзакции и отдельные сеансы PostgreSQL."""

from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager
from datetime import timedelta
from threading import Barrier, Event
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import OperationalError, connection, connections, transaction
from django.test import TransactionTestCase
from django.utils import timezone

from products.models import (
    Category, Parameter, Product, ProductInfo, ProductParameter, Shop, ShopCategory,
)

from . import price_import as service
from .models import PriceImport
from .test_price_import import PRICE, supplier


TIMEOUT = 15
UPDATE = PRICE.replace(b"250", b"190").replace(b"RU", b"FR").replace(b"quantity: 3", b"quantity: 8")
OTHER = UPDATE.replace(b"Store", b"Second")


def await_event(event):
    if not event.wait(TIMEOUT):
        raise AssertionError("Не достигнута контрольная точка импорта")


def worker(user_id, content):
    # Django хранит подключения в контексте потока. Не передаём ORM-объекты.
    try:
        with connection.cursor() as cursor:
            cursor.execute("SET lock_timeout = '10s'")
            cursor.execute("SET statement_timeout = '20s'")
        user = get_user_model().objects.get(pk=user_id)
        return service.import_price(supplier=user, content=content).pk
    finally:
        connections.close_all()


@contextmanager
def paused_update(user_id, *, rollback=False):
    # Пауза внутри atomic после записи каталога. При rollback успеваем
    # записать и статус succeeded, но ещё не фиксируем транзакцию.
    entered, release = Event(), Event()
    succeed = PriceImport.succeed

    def pause(job):
        if rollback:
            succeed(job)
        entered.set()
        await_event(release)
        if rollback:
            raise RuntimeError("forced rollback")
        succeed(job)

    with patch.object(PriceImport, "succeed", pause), ThreadPoolExecutor(1) as pool:
        future = pool.submit(worker, user_id, UPDATE)
        try:
            if not entered.wait(TIMEOUT):
                future.result(timeout=TIMEOUT)
                raise AssertionError("Импорт не дошёл до succeed()")
            yield
        finally:
            release.set()
        if rollback:
            try:
                future.result(timeout=TIMEOUT)
            except RuntimeError as exc:
                if str(exc) != "forced rollback":
                    raise
            else:
                raise AssertionError("Ожидался откат импорта")
        else:
            future.result(timeout=TIMEOUT)


@skipUnless(connection.vendor == "postgresql", "Требуется PostgreSQL")
class ConcurrentImportTests(TransactionTestCase):
    def setUp(self):
        self.user = supplier()

    def check_offer(self, user, price, quantity, language):
        offer = ProductInfo.objects.get(shop__user=user, external_id=21)
        self.assertEqual((offer.price, offer.quantity), (price, quantity))
        self.assertEqual(offer.parameters.get(parameter__name="language").value, language)

    def test_simultaneous_start_for_one_supplier(self):
        # Обе заявки уже зарегистрированы. Победитель держит running,
        # пока вторая транзакция не получит конфликт частичного индекса.
        gate, release = Barrier(2, timeout=TIMEOUT), Event()
        start, succeed = PriceImport.start, PriceImport.succeed

        def together(job):
            gate.wait()
            start(job)

        def hold(job):
            await_event(release)
            succeed(job)

        with patch.object(PriceImport, "start", together), patch.object(PriceImport, "succeed", hold):
            with ThreadPoolExecutor(2) as pool:
                tasks = {pool.submit(worker, self.user.pk, data): data for data in (PRICE, UPDATE)}
                try:
                    done, pending = wait(tasks, timeout=TIMEOUT, return_when=FIRST_COMPLETED)
                    self.assertEqual(len(done), 1)
                    with self.assertRaises(service.ImportConflict) as error:
                        done.pop().result()
                    self.assertEqual(error.exception.code, "import_in_progress")
                    self.assertEqual(PriceImport.objects.filter(status="running").count(), 1)
                    self.assertEqual(PriceImport.objects.get(status="failed").error_code, "import_in_progress")
                finally:
                    release.set()
                winner = pending.pop()
                self.assertEqual(PriceImport.objects.get(pk=winner.result(timeout=TIMEOUT)).status, "succeeded")
        self.assertEqual(PriceImport.objects.count(), 2)
        self.assertEqual(ProductInfo.objects.count(), 1)
        expected = (250, 3, "RU") if tasks[winner] == PRICE else (190, 8, "FR")
        self.check_offer(self.user, *expected)

    def run_pair(self, other, content):
        with ThreadPoolExecutor(2) as pool:
            first = pool.submit(worker, self.user.pk, PRICE)
            second = pool.submit(worker, other.pk, content)
            ids = [task.result(timeout=2 * TIMEOUT) for task in (first, second)]
        self.assertEqual(PriceImport.objects.filter(pk__in=ids, status="succeeded").count(), 2)

    def test_shared_catalog_does_not_duplicate_products(self):
        other = supplier("second@example.com")
        gate = Barrier(2, timeout=TIMEOUT)
        categories = service._categories

        def together(shop, rows):
            gate.wait()
            return categories(shop, rows)

        with patch.object(service, "_categories", together):
            self.run_pair(other, OTHER)
        for model, count in ((Shop, 2), (ShopCategory, 2), (Category, 1), (Product, 1),
                             (ProductInfo, 2), (Parameter, 2), (ProductParameter, 4)):
            self.assertEqual(model.objects.count(), count, model.__name__)
        self.check_offer(self.user, 250, 3, "RU")
        self.check_offer(other, 190, 8, "FR")

    def test_disjoint_catalogs_reach_commit_together(self):
        other = supplier("second@example.com")
        data = (OTHER.replace(b"Books", b"Tools").replace(b"Django", b"Hammer")
                .replace(b"language", b"origin").replace(b"pages", b"weight"))
        gate, succeed = Barrier(2, timeout=TIMEOUT), PriceImport.succeed

        def together(job):
            gate.wait()
            succeed(job)

        with patch.object(PriceImport, "succeed", together):
            self.run_pair(other, data)
        self.assertEqual(Product.objects.count(), 2)
        self.assertEqual(ProductInfo.objects.get(shop__user=other).product.name, "Hammer")
        self.check_offer(self.user, 250, 3, "RU")

    def test_uncommitted_catalog_is_invisible(self):
        service.import_price(supplier=self.user, content=PRICE)
        with paused_update(self.user.pk):
            job = PriceImport.objects.get(status="running")
            self.check_offer(self.user, 250, 3, "RU")
        job.refresh_from_db()
        self.assertEqual(job.status, "succeeded")
        self.check_offer(self.user, 190, 8, "FR")

    def test_existing_offer_is_locked_until_commit(self):
        service.import_price(supplier=self.user, content=PRICE)
        with paused_update(self.user.pk):
            with self.assertRaises(OperationalError) as error, transaction.atomic():
                ProductInfo.objects.select_for_update(nowait=True).get()
            cause = error.exception.__cause__
            state = getattr(cause, "sqlstate", None) or getattr(cause, "pgcode", None)
            self.assertEqual(state, "55P03")  # PostgreSQL: lock_not_available
        with transaction.atomic():
            self.assertEqual(ProductInfo.objects.select_for_update(nowait=True).get().quantity, 8)

    def test_rollback_is_invisible_and_retry_works(self):
        service.import_price(supplier=self.user, content=PRICE)
        with paused_update(self.user.pk, rollback=True):
            job = PriceImport.objects.get(status="running")
            self.check_offer(self.user, 250, 3, "RU")
        job.refresh_from_db()
        self.assertEqual((job.status, job.error_code), ("failed", "import_error"))
        self.check_offer(self.user, 250, 3, "RU")
        retry = service.import_price(supplier=self.user, content=UPDATE)
        self.assertEqual(retry.status, "succeeded")
        self.assertFalse(PriceImport.objects.filter(status="running").exists())
        self.check_offer(self.user, 190, 8, "FR")

    def test_concurrent_stock_change_is_not_overwritten(self):
        service.import_price(supplier=self.user, content=PRICE)
        entered, apply_price = Event(), service._apply

        def signal(job, data):
            entered.set()
            return apply_price(job, data)

        with patch.object(service, "_apply", signal), ThreadPoolExecutor(1) as pool:
            # Поток импорта не может захватить предложение до выхода из atomic.
            # Обязательно освобождаем блокировку ДО ожидания результата потока.
            with transaction.atomic():
                offer = ProductInfo.objects.select_for_update(no_key=True).get()
                task = pool.submit(worker, self.user.pk, UPDATE)
                await_event(entered)
                job = PriceImport.objects.get(status="running")
                # Гарантируем строго более позднюю метку даже на грубых часах ОС.
                stamp = max(timezone.now(), job.created_at + timedelta(microseconds=1))
                ProductInfo.objects.filter(pk=offer.pk).update(quantity=1, updated_at=stamp)
            with self.assertRaises(service.ImportConflict) as error:
                task.result(timeout=TIMEOUT)
        self.assertEqual(error.exception.code, "offer_changed")
        job.refresh_from_db()
        self.assertEqual((job.status, job.error_code), ("failed", "offer_changed"))
        self.check_offer(self.user, 250, 1, "RU")
