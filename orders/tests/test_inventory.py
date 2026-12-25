"""Склад: транзакции, API, совместимость с заказами до миграции."""

from unittest.mock import patch

from django.db import IntegrityError, transaction
from django.test import TestCase
from rest_framework.test import APIClient

from orders import exceptions as errors
from orders import services, workflows
from orders.models import Order, OrderItem, OrderStatusHistory, SupplierOrder
from orders.tests.factories import create_buyer, create_contact, create_product_info


class InventoryTests(TestCase):
    def setUp(self):
        self.user = create_buyer()
        self.contact = create_contact(user=self.user)
        self.offer = create_product_info(quantity=10)

    def add(self, qty=4, offer=None):
        return services.add_item(
            user=self.user, product_info_id=(offer or self.offer).pk, quantity=qty,
        )

    def place(self):
        return services.checkout(user=self.user, contact_id=self.contact.pk)

    def cancel(self, order):
        return workflows.cancel_order(order_id=order.pk, actor=self.user)

    def stock(self, amount, offer=None):
        offer = offer or self.offer
        offer.refresh_from_db()
        self.assertEqual(offer.quantity, amount)

    def test_cart_never_debits(self):
        item = self.add()
        self.stock(10)
        services.set_item_quantity(user=self.user, item_id=item.pk, quantity=9)
        self.stock(10)
        services.remove_item(user=self.user, item_id=item.pk)
        self.stock(10)

    def test_entire_stock_and_duplicate_checkout(self):
        self.add(10)
        order = self.place()
        self.stock(0)
        self.assertEqual(order.items.get().debited_quantity, 10)
        with self.assertRaises(errors.EmptyBasketError):
            self.place()
        self.stock(0)

    def test_multiple_products_one_supplier(self):
        second = create_product_info(shop=self.offer.shop, quantity=8)
        self.add(3, second)
        self.add()
        order = self.place()
        self.assertEqual(order.supplier_orders.count(), 1)
        self.stock(6)
        self.stock(5, second)
        self.cancel(order)
        self.stock(10)
        self.stock(8, second)

    def test_shortage_keeps_cart_and_other_stock(self):
        other = create_product_info(quantity=5)
        self.add()
        self.add(5, other)
        type(other).objects.filter(pk=other.pk).update(quantity=1)
        with self.assertRaises(errors.InsufficientStockError):
            self.place()
        self.stock(10)
        self.stock(1, other)
        cart = Order.objects.get(user=self.user, status="basket")
        self.assertEqual(cart.items.filter(debited_quantity=0).count(), 2)
        self.assertFalse(SupplierOrder.objects.filter(order=cart).exists())

    def test_late_checkout_failure_rolls_back_debit(self):
        item = self.add()
        with patch.object(OrderStatusHistory.objects, "create", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.place()
        self.stock(10)
        item.refresh_from_db()
        self.assertEqual(item.order.status, "basket")
        self.assertIsNone(item.supplier_order_id)
        self.assertEqual(item.debited_quantity, 0)

    def test_partial_then_full_cancel(self):
        other = create_product_info(quantity=8)
        self.add()
        self.add(3, other)
        order = self.place()
        self.stock(6)
        self.stock(5, other)
        part = order.supplier_orders.get(shop=self.offer.shop)
        workflows.update_supplier_order(
            part_id=part.pk, actor=part.shop.user, status="canceled",
        )
        self.stock(10)
        self.stock(5, other)
        self.assertEqual(part.items.get().debited_quantity, 0)
        self.cancel(order)
        self.stock(10)
        self.stock(8, other)
        self.assertFalse(order.items.exclude(debited_quantity=0).exists())
        with self.assertRaises(errors.OrderCancellationNotAllowedError):
            self.cancel(order)
        self.stock(10)
        self.stock(8, other)

    def test_legacy_order_without_debit(self):
        self.add()
        order = self.place()
        # Состояние после миграции заказа, оформленного до складского учёта.
        order.items.update(debited_quantity=0)
        type(self.offer).objects.filter(pk=self.offer.pk).update(quantity=10)
        self.cancel(order)
        self.stock(10)

    def test_failed_cancel_rolls_back_return(self):
        self.add()
        order = self.place()
        with patch.object(OrderStatusHistory.objects, "create", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.cancel(order)
        self.stock(6)
        self.assertEqual(order.items.get().debited_quantity, 4)
        self.assertEqual(order.supplier_orders.get().status, "new")
        self.cancel(order)
        self.stock(10)

    def test_inactive_offer_still_receives_return(self):
        self.add()
        order = self.place()
        type(self.offer).objects.filter(pk=self.offer.pk).update(is_active=False)
        services.change_order_status(order_id=order.pk, new_status="canceled")
        self.stock(10)
        self.assertFalse(self.offer.is_active)
        self.assertEqual(order.supplier_orders.get().status, "canceled")

    def test_delivered_is_not_restocked(self):
        self.add()
        order = self.place()
        part = order.supplier_orders.get()
        for status in ("confirmed", "assembled", "sent", "delivered"):
            workflows.update_supplier_order(
                part_id=part.pk, actor=part.shop.user, status=status,
            )
            self.stock(6)
        with self.assertRaises(errors.OrderCancellationNotAllowedError):
            self.cancel(order)
        self.stock(6)

    def test_inconsistent_debit_is_rejected_by_database(self):
        item = self.add()
        with self.assertRaises(IntegrityError), transaction.atomic():
            OrderItem.objects.filter(pk=item.pk).update(debited_quantity=4)
        self.place()
        with self.assertRaises(IntegrityError), transaction.atomic():
            OrderItem.objects.filter(pk=item.pk).update(debited_quantity=3)

    def test_api_checkout_and_cancel(self):
        self.add()
        client = APIClient()
        client.force_authenticate(user=self.user)
        url = "/api/v1/orders/"
        response = client.post(url, {"contact_id": self.contact.pk}, format="json")
        self.assertEqual(response.status_code, 201)
        self.stock(6)
        order = Order.objects.get(user=self.user, status="new")
        cancel = f"{url}{order.pk}/cancel/"
        self.assertEqual(client.post(cancel).status_code, 200)
        self.assertEqual(client.post(cancel).status_code, 409)
        self.stock(10)

    def test_admin_cancel(self):
        self.add()
        order = self.place()
        admin = create_buyer()
        admin.is_staff = True
        workflows.update_order(order_id=order.pk, actor=admin, status="canceled")
        self.stock(10)
