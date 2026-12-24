from decimal import Decimal

from django.test import TestCase

from orders.models import OrderStatusHistory
from orders.states import (
    OrderStatus,
    SupplierOrderStatus,
)

from .factories import (
    create_basket,
    create_buyer,
    create_contact,
    create_order_history,
    create_order_item,
    create_placed_order,
    create_product_info,
    create_shop,
    create_supplier_order,
)


class OrderModelTests(TestCase):
    def setUp(self):
        self.user = create_buyer()
        self.contact = create_contact(user=self.user)
        self.basket = create_basket(
            user=self.user,
            contact=self.contact,
        )

    def test_new_order_is_basket(self):
        self.assertTrue(self.basket.is_basket)
        self.assertFalse(self.basket.is_placed)
        self.assertIsNone(self.basket.total_amount)
        self.assertEqual(self.basket.status, OrderStatus.BASKET)

    def test_basket_total_is_calculated_from_items(self):
        first_product_info = create_product_info(
            price=Decimal("125.50"),
            quantity=10,
        )
        second_product_info = create_product_info(
            price=Decimal("80.00"),
            quantity=5,
        )

        create_order_item(
            order=self.basket,
            product_info=first_product_info,
            quantity=2,
        )
        create_order_item(
            order=self.basket,
            product_info=second_product_info,
            quantity=3,
        )

        self.assertEqual(
            self.basket.calculate_total(),
            Decimal("491.00"),
        )
        self.assertEqual(self.basket.total, Decimal("491.00"))
        self.assertEqual(self.basket.items_count, 2)
        self.assertEqual(self.basket.total_quantity, 5)
        self.assertFalse(self.basket.is_empty)

    def test_order_item_line_total(self):
        product_info = create_product_info(
            price=Decimal("2499.99"),
            quantity=10,
        )

        item = create_order_item(
            order=self.basket,
            product_info=product_info,
            quantity=4,
        )

        self.assertEqual(
            item.line_total,
            Decimal("9999.96"),
        )

    def test_placed_order_contains_delivery_snapshot(self):
        order = create_placed_order(
            user=self.user,
            contact=self.contact,
            total_amount=Decimal("1500.00"),
        )

        self.assertFalse(order.is_basket)
        self.assertTrue(order.is_placed)
        self.assertEqual(order.status, OrderStatus.NEW)
        self.assertEqual(order.total, Decimal("1500.00"))
        self.assertEqual(
            order.delivery_snapshot["city"],
            self.contact.city,
        )
        self.assertEqual(
            order.delivery_snapshot["street"],
            self.contact.street,
        )

    def test_supplier_order_status_summary(self):
        order = create_placed_order(
            user=self.user,
            contact=self.contact,
            total_amount=Decimal("3000.00"),
        )

        first_shop = create_shop()
        second_shop = create_shop()

        create_supplier_order(
            order=order,
            shop=first_shop,
            status=SupplierOrderStatus.CONFIRMED,
            total_amount=Decimal("2000.00"),
        )
        create_supplier_order(
            order=order,
            shop=second_shop,
            status=SupplierOrderStatus.CANCELED,
            total_amount=Decimal("1000.00"),
        )

        summary = order.get_supplier_status_summary()

        self.assertEqual(
            summary.status,
            OrderStatus.CONFIRMED,
        )
        self.assertTrue(summary.is_partially_canceled)
        self.assertTrue(summary.can_cancel_all)

    def test_fulfillment_amount_excludes_canceled_supplier_order(self):
        order = create_placed_order(
            user=self.user,
            contact=self.contact,
            total_amount=Decimal("3000.00"),
        )

        active_shop = create_shop()
        canceled_shop = create_shop()

        create_supplier_order(
            order=order,
            shop=active_shop,
            status=SupplierOrderStatus.NEW,
            total_amount=Decimal("2000.00"),
        )
        create_supplier_order(
            order=order,
            shop=canceled_shop,
            status=SupplierOrderStatus.CANCELED,
            total_amount=Decimal("1000.00"),
        )

        self.assertEqual(
            order.fulfillment_amount,
            Decimal("2000.00"),
        )

    def test_order_status_history_creation(self):
        order = create_placed_order(
            user=self.user,
            contact=self.contact,
        )

        history = create_order_history(
            order=order,
            previous_status=None,
            new_status=OrderStatus.NEW,
        )

        self.assertIsInstance(history, OrderStatusHistory)
        self.assertEqual(history.order_id, order.id)
        self.assertIsNone(history.previous_status)
        self.assertEqual(history.new_status, OrderStatus.NEW)

    def test_empty_basket_has_zero_total(self):
        self.assertTrue(self.basket.is_empty)
        self.assertEqual(
            self.basket.calculate_total(),
            Decimal("0.00"),
        )
        self.assertEqual(self.basket.total_quantity, 0)
        self.assertEqual(self.basket.items_count, 0)