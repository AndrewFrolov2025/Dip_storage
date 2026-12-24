from decimal import Decimal

from django.test import TestCase

from orders.exceptions import (
    EmptyBasketError,
    InsufficientStockError,
    InvalidOrderTransitionError,
    OrderAlreadyProcessedError,
)
from orders.services import (
    cancel_order,
    confirm_order,
    update_order_status,
)
from orders.states import OrderStatus

from .factories import (
    create_basket,
    create_contact,
    create_order_item,
    create_product_info,
    create_user,
)


class OrderServiceTests(TestCase):
    def setUp(self):
        self.user = create_user()
        self.contact = create_contact(
            user=self.user,
        )
        self.offer = create_product_info(
            price=Decimal("1250.00"),
            quantity=10,
        )
        self.order = create_basket(
            user=self.user,
            contact=self.contact,
        )

    def test_confirm_order_creates_placed_order(self):
        create_order_item(
            order=self.order,
            product_info=self.offer,
            quantity=2,
        )

        confirmed = confirm_order(self.order)

        self.assertEqual(
            confirmed.status,
            OrderStatus.NEW,
        )
        self.assertEqual(
            confirmed.total_amount,
            Decimal("2500.00"),
        )
        self.assertTrue(confirmed.placed_at)
        self.assertEqual(
            confirmed.supplier_orders.count(),
            1,
        )

    def test_confirm_order_reduces_product_stock(self):
        create_order_item(
            order=self.order,
            product_info=self.offer,
            quantity=3,
        )

        confirm_order(self.order)

        self.offer.refresh_from_db()

        self.assertEqual(
            self.offer.quantity,
            7,
        )

    def test_confirm_empty_order_fails(self):
        with self.assertRaises(EmptyBasketError):
            confirm_order(self.order)

    def test_confirm_order_twice_fails(self):
        create_order_item(
            order=self.order,
            product_info=self.offer,
            quantity=1,
        )

        confirm_order(self.order)

        with self.assertRaises(OrderAlreadyProcessedError):
            confirm_order(self.order)

    def test_insufficient_stock_rolls_back_transaction(self):
        create_order_item(
            order=self.order,
            product_info=self.offer,
            quantity=11,
        )

        with self.assertRaises(InsufficientStockError):
            confirm_order(self.order)

        self.offer.refresh_from_db()
        self.order.refresh_from_db()

        self.assertEqual(
            self.offer.quantity,
            10,
        )
        self.assertEqual(
            self.order.status,
            OrderStatus.BASKET,
        )
        self.assertEqual(
            self.order.supplier_orders.count(),
            0,
        )

    def test_cancel_order_changes_status_and_restores_stock(self):
        create_order_item(
            order=self.order,
            product_info=self.offer,
            quantity=1,
        )

        confirm_order(self.order)
        cancelled = cancel_order(self.order)

        self.assertEqual(
            cancelled.status,
            OrderStatus.CANCELED,
        )

        self.offer.refresh_from_db()

        self.assertEqual(
            self.offer.quantity,
            10,
        )

    def test_invalid_status_transition_fails(self):
        create_order_item(
            order=self.order,
            product_info=self.offer,
            quantity=1,
        )

        confirm_order(self.order)

        with self.assertRaises(InvalidOrderTransitionError):
            update_order_status(
                self.order,
                OrderStatus.BASKET,
            )
