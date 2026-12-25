"""Только PostgreSQL: отдельное соединение на каждого участника гонки."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless

from django.db import close_old_connections, connection, connections
from django.test import TransactionTestCase

from orders import exceptions as errors
from orders import services, workflows
from orders.models import Order
from orders.tests.factories import create_buyer, create_contact, create_product_info


@skipUnless(connection.vendor == "postgresql", "Требуются блокировки PostgreSQL")
class StockConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.offer = create_product_info(quantity=10)

    def prepare(self, *lines):
        buyer = create_buyer()
        contact = create_contact(user=buyer)
        for offer, amount in lines:
            services.add_item(user=buyer, product_info_id=offer.pk, quantity=amount)
        return buyer, contact.pk

    @staticmethod
    def place(customer):
        buyer, contact_id = customer
        return services.checkout(user=buyer, contact_id=contact_id).pk

    def race(self, *jobs):
        barrier = Barrier(len(jobs), timeout=12)

        def run(job):
            close_old_connections()
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SET lock_timeout = '8s'")
                    cursor.execute("SET statement_timeout = '12s'")
                    cursor.execute("SELECT pg_backend_pid()")
                    pid = cursor.fetchone()[0]
                barrier.wait()
                try:
                    job()
                except errors.OrderError as exc:
                    return pid, type(exc)
                return pid, None
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
            results = list(pool.map(run, jobs))
        self.assertEqual(len(set(pid for pid, _ in results)), len(jobs))
        return [outcome for _, outcome in results]

    def test_two_buyers_cannot_oversell(self):
        a = self.prepare((self.offer, 7))
        b = self.prepare((self.offer, 6))
        results = self.race(lambda: self.place(a), lambda: self.place(b))
        self.assertCountEqual(results, [None, errors.InsufficientStockError])
        sold = Order.objects.get(status="new").items.get().quantity
        self.offer.refresh_from_db()
        self.assertIn(sold, (6, 7))
        self.assertEqual(self.offer.quantity, 10 - sold)
        self.assertEqual(Order.objects.get(status="basket").items.get().debited_quantity, 0)

    def test_reversed_baskets_with_enough_stock(self):
        second = create_product_info(quantity=8)
        a = self.prepare((self.offer, 6), (second, 3))
        b = self.prepare((second, 5), (self.offer, 4))
        self.assertEqual(self.race(lambda: self.place(a), lambda: self.place(b)), [None, None])
        self.offer.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual((self.offer.quantity, second.quantity), (0, 0))

    def test_double_checkout_of_same_cart(self):
        a = self.prepare((self.offer, 3))
        results = self.race(lambda: self.place(a), lambda: self.place(a))
        self.assertCountEqual(results, [None, errors.EmptyBasketError])
        self.offer.refresh_from_db()
        self.assertEqual(self.offer.quantity, 7)
        self.assertEqual(Order.objects.filter(user=a[0], status="new").count(), 1)

    def test_buyer_and_supplier_compete_to_cancel(self):
        a = self.prepare((self.offer, 5))
        order = Order.objects.get(pk=self.place(a))
        part = order.supplier_orders.get()
        actor = part.shop.user
        outcomes = self.race(
            lambda: workflows.cancel_order(order_id=order.pk, actor=a[0]),
            lambda: workflows.update_supplier_order(
                part_id=part.pk, actor=actor, status="canceled",
            ),
        )
        self.assertEqual(outcomes.count(None), 1)
        self.assertIn(next(x for x in outcomes if x is not None), (
            errors.OrderCancellationNotAllowedError,
            errors.InvalidSupplierOrderTransitionError,
        ))
        self.offer.refresh_from_db()
        order.refresh_from_db()
        self.assertEqual(self.offer.quantity, 10)
        self.assertEqual(order.status, "canceled")
        self.assertEqual(order.items.get().debited_quantity, 0)
        self.assertEqual(order.status_history.filter(new_status="canceled").count(), 1)
