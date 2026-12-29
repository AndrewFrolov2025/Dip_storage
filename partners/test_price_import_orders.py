"""Проверка цепочки прайс-лист → предложение → корзина → заказ → отмена."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Event
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection, connections, transaction
from django.test import TestCase, TransactionTestCase

from orders import exceptions as errors
from orders import services, workflows
from orders.models import (
    OrderStatusHistory, SupplierOrderStatusHistory,
)
from orders.states import OrderStatus, SupplierOrderStatus
from orders.tests.factories import create_buyer, create_contact
from products.models import ProductInfo

from .models import PriceImport
from .price_import import ImportConflict, import_price
from .test_price_import import PRICE, SECOND, supplier


# PRICE: магазин Store, товар 21, цена 250, доступно 3 штуки.
REPRICED = PRICE.replace(b"price: 250", b"price: 190")
LOW = PRICE.replace(b"quantity: 3", b"quantity: 1")
RESTOCK = PRICE.replace(b"quantity: 3", b"quantity: 8")


class ImportOrderFixture:
    def setUp(self):
        super().setUp()
        self.vendor = supplier()
        self.buyer = create_buyer()
        self.contact = create_contact(user=self.buyer)
        self.load(PRICE)
        self.offer = ProductInfo.objects.get(shop__user=self.vendor, external_id=21)
        self.item = services.add_item(
            user=self.buyer, product_info_id=self.offer.pk, quantity=2,
        )

    def load(self, content):
        job = import_price(supplier=self.vendor, content=content)
        self.assertEqual(job.status, "succeeded")
        return job

    def place(self):
        return services.checkout(user=self.buyer, contact_id=self.contact.pk)

    def cancel(self):
        return workflows.cancel_order(order_id=self.item.order_id, actor=self.buyer)

    def check_offer(self, quantity, price=250):
        self.offer.refresh_from_db()
        self.assertEqual(self.offer.quantity, quantity)
        self.assertEqual(self.offer.price, Decimal(price))

    def check_basket(self):
        self.item.refresh_from_db()
        order = self.item.order
        self.assertEqual(order.status, OrderStatus.BASKET)
        self.assertIsNone(order.total_amount)
        self.assertIsNone(self.item.supplier_order_id)
        self.assertEqual(self.item.debited_quantity, 0)
        self.assertEqual(self.item.unit_price, Decimal("250.00"))
        self.assertFalse(order.supplier_orders.exists())
        self.assertFalse(OrderStatusHistory.objects.filter(order=order).exists())
        self.assertFalse(SupplierOrderStatusHistory.objects.exists())

    def check_order(self):
        self.item.refresh_from_db()
        order = self.item.order
        part = order.supplier_orders.get()
        self.assertEqual(order.status, OrderStatus.NEW)
        self.assertEqual(part.status, SupplierOrderStatus.NEW)
        self.assertEqual(part.shop_id, self.offer.shop_id)
        self.assertEqual(self.item.supplier_order_id, part.pk)
        self.assertEqual(self.item.product_info_id, self.offer.pk)
        self.assertEqual(self.item.debited_quantity, 2)
        self.assertEqual(self.item.unit_price, Decimal("250.00"))
        self.assertEqual(order.total_amount, Decimal("500.00"))
        self.assertEqual(part.total_amount, order.total_amount)


class ImportOrderTests(ImportOrderFixture, TestCase):
    def test_basket_does_not_debit_and_checkout_does(self):
        self.check_basket()
        self.check_offer(3)
        order = self.place()
        self.assertEqual(order.pk, self.item.order_id)
        self.check_order()
        self.check_offer(1)

    def test_cancel_restores_only_once(self):
        self.place()
        self.check_offer(1)
        order = self.cancel()
        self.assertEqual(order.status, OrderStatus.CANCELED)
        self.assertEqual(order.supplier_orders.get().status, SupplierOrderStatus.CANCELED)
        self.item.refresh_from_db()
        self.assertEqual(self.item.debited_quantity, 0)
        self.check_offer(3)
        with self.assertRaises(errors.OrderCancellationNotAllowedError):
            self.cancel()
        self.check_offer(3)

    def test_repricing_open_basket_rejects_checkout(self):
        self.load(REPRICED)
        with self.assertRaises(errors.OrderPriceChangedError):
            self.place()
        self.check_basket()
        self.check_offer(3, 190)

    def test_shortage_keeps_basket_and_retry_after_replenishment_works(self):
        self.load(LOW)
        with self.assertRaises(errors.InsufficientStockError):
            self.place()
        self.check_basket()
        self.check_offer(1)
        self.load(RESTOCK)
        self.place()
        self.check_order()
        self.check_offer(6)

    def test_new_price_applies_only_to_next_order(self):
        self.place()
        self.load(REPRICED.replace(b"quantity: 3", b"quantity: 1"))
        self.check_offer(1, 190)
        self.check_order()
        services.add_item(user=self.buyer, product_info_id=self.offer.pk, quantity=1)
        second = self.place()
        self.assertNotEqual(second.pk, self.item.order_id)
        self.assertEqual(second.total_amount, Decimal("190.00"))
        self.check_order()
        self.check_offer(0, 190)

    def test_repeat_file_sets_absolute_stock_without_duplicate_offer(self):
        self.place()
        self.check_offer(1)
        self.load(PRICE)
        self.check_offer(3)  # Абсолютный снимок, не дельта и не пропуск по хешу.
        self.assertEqual(ProductInfo.objects.get(shop=self.offer.shop, external_id=21).pk,
                         self.offer.pk)
        self.check_order()

    def test_cancel_adds_debit_to_new_available_quantity(self):
        self.place()
        self.load(RESTOCK)
        self.check_offer(8)
        self.cancel()
        self.check_offer(10)
        self.item.refresh_from_db()
        self.assertEqual(self.item.debited_quantity, 0)

    def test_partial_price_does_not_touch_omitted_offer(self):
        self.load(PRICE + SECOND)
        other = ProductInfo.objects.get(shop=self.offer.shop, external_id=22)
        services.add_item(user=self.buyer, product_info_id=other.pk, quantity=1)
        self.assertEqual(self.place().total_amount, Decimal("650.00"))
        self.load(RESTOCK)
        self.check_offer(8)
        other.refresh_from_db()
        self.assertEqual(other.quantity, 1)
        self.cancel()
        other.refresh_from_db()
        self.assertEqual(other.quantity, 2)

    def test_two_vendors_same_external_id_are_isolated(self):
        vendor = supplier("another@example.com")
        import_price(supplier=vendor, content=REPRICED.replace(b"Store", b"Other"))
        other = ProductInfo.objects.get(shop__user=vendor, external_id=21)
        services.add_item(user=self.buyer, product_info_id=other.pk, quantity=1)
        order = self.place()
        self.assertEqual(order.total_amount, Decimal("690.00"))
        self.assertEqual(order.supplier_orders.count(), 2)
        self.check_offer(1)
        self.load(RESTOCK)
        other.refresh_from_db()
        self.assertEqual((other.quantity, other.price), (2, Decimal("190.00")))
        self.cancel()
        self.check_offer(10)
        other.refresh_from_db()
        self.assertEqual(other.quantity, 3)

    def test_checkout_failure_after_debit_rolls_back_order_and_stock(self):
        # История создаётся уже после списания и создания заказа поставщика.
        with patch.object(OrderStatusHistory.objects, "create",
                          side_effect=RuntimeError("history write failed")):
            with self.assertRaisesRegex(RuntimeError, "history write failed"):
                self.place()
        self.check_basket()
        self.check_offer(3)
        self.assertEqual(PriceImport.objects.get(supplier=self.vendor).status, "succeeded")
        self.place()
        self.check_offer(1)

    def test_failed_import_after_checkout_preserves_debit_and_order(self):
        self.place()
        with patch.object(PriceImport, "succeed", side_effect=RuntimeError("finish failed")):
            with self.assertRaisesRegex(RuntimeError, "finish failed"):
                self.load(REPRICED)
        failure = PriceImport.objects.get(supplier=self.vendor, status="failed")
        self.assertEqual(failure.error_code, "import_error")
        self.check_order()
        self.check_offer(1)
        self.cancel()
        self.check_offer(3)

    def test_failed_cancellation_rolls_back_stock_and_history(self):
        self.place()
        with patch.object(OrderStatusHistory.objects, "create",
                          side_effect=RuntimeError("cancel failed")):
            with self.assertRaisesRegex(RuntimeError, "cancel failed"):
                self.cancel()
        self.check_order()
        self.check_offer(1)
        self.assertEqual(OrderStatusHistory.objects.filter(order_id=self.item.order_id).count(), 1)
        self.assertEqual(SupplierOrderStatusHistory.objects.count(), 1)
        self.cancel()
        self.check_offer(3)


TIMEOUT = 15


def run_in_session(ready, operation, user_pk, **kwargs):
    """Второй сеанс: сигнал непосредственно перед запросом блокировки ProductInfo."""
    def mark_lock(execute, sql, params, many, context):
        if ProductInfo._meta.db_table in sql and "FOR NO KEY UPDATE" in sql.upper():
            ready.set()
        return execute(sql, params, many, context)

    try:
        with connection.cursor() as cursor:
            cursor.execute("SET lock_timeout = '10s'")
            cursor.execute("SET statement_timeout = '20s'")
        user = get_user_model().objects.get(pk=user_pk)
        with connection.execute_wrapper(mark_lock):
            if operation == "checkout":
                return services.checkout(user=user, **kwargs).pk
            if operation == "import":
                return import_price(supplier=user, **kwargs).pk
            raise ValueError(operation)
    finally:
        connections.close_all()


@skipUnless(connection.vendor == "postgresql", "Нужны блокировки PostgreSQL")
class ImportCheckoutConcurrencyTests(ImportOrderFixture, TransactionTestCase):
    def wait_for_query(self, ready, future):
        if not ready.wait(TIMEOUT):
            if future.done():
                future.result()
            self.fail("Второй сеанс не дошёл до блокировки предложения")
        self.assertFalse(future.done())

    def test_checkout_reads_committed_import_and_debits_fresh_stock(self):
        ready = Event()
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                self.load(RESTOCK)
                future = pool.submit(run_in_session, ready, "checkout", self.buyer.pk,
                                     contact_id=self.contact.pk)
                self.wait_for_query(ready, future)
            self.assertEqual(future.result(timeout=TIMEOUT), self.item.order_id)
        self.check_order()
        self.check_offer(6)

    def test_concurrent_repricing_blocks_stale_checkout(self):
        ready = Event()
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                self.load(REPRICED)
                future = pool.submit(run_in_session, ready, "checkout", self.buyer.pk,
                                     contact_id=self.contact.pk)
                self.wait_for_query(ready, future)
            with self.assertRaises(errors.OrderPriceChangedError):
                future.result(timeout=TIMEOUT)
        self.check_basket()
        self.check_offer(3, 190)

    def test_import_registered_before_debit_cannot_overwrite_checkout(self):
        ready = Event()
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                ProductInfo.objects.select_for_update(no_key=True).get(pk=self.offer.pk)
                future = pool.submit(run_in_session, ready, "import", self.vendor.pk,
                                     content=RESTOCK)
                self.wait_for_query(ready, future)
                # Задание импорта уже зарегистрировано, списание произойдёт позже.
                self.place()
            with self.assertRaises(ImportConflict) as caught:
                future.result(timeout=TIMEOUT)
        self.assertEqual(caught.exception.code, "offer_changed")
        failure = PriceImport.objects.get(supplier=self.vendor, status="failed")
        self.assertEqual(failure.error_code, "offer_changed")
        self.check_offer(1)
        self.check_order()

    def test_checkout_after_import_rollback_uses_old_price_and_stock(self):
        ready = Event()
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                self.load(REPRICED)
                future = pool.submit(run_in_session, ready, "checkout", self.buyer.pk,
                                     contact_id=self.contact.pk)
                self.wait_for_query(ready, future)
                transaction.set_rollback(True)
            self.assertEqual(future.result(timeout=TIMEOUT), self.item.order_id)
        self.assertEqual(PriceImport.objects.filter(supplier=self.vendor).count(), 1)
        self.check_order()
        self.check_offer(1)
