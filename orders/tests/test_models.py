from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from orders.models import (
    Order,
    OrderItem,
    OrderStatusHistory,
    SupplierOrder,
    SupplierOrderStatusHistory,
)
from orders.states import (
    OrderStatus,
    SupplierOrderStatus,
)

from .factories import (
    create_basket,
    create_buyer,
    create_contact,
    create_order_item,
    create_placed_order,
    create_product_info,
    create_shop,
    create_supplier_order,
    create_supplier_order_history,
)


class OrderModelTests(TestCase):
    def test_basket_properties_and_defaults(self):
        basket = create_basket()

        self.assertTrue(basket.is_basket)
        self.assertFalse(basket.is_placed)
        self.assertTrue(basket.is_empty)
        self.assertEqual(basket.total, Decimal("0.00"))
        self.assertEqual(basket.calculate_total(), Decimal("0.00"))
        self.assertEqual(basket.items_count, 0)
        self.assertEqual(basket.total_quantity, 0)
        self.assertEqual(basket.supplier_orders_count, 0)

    def test_basket_calculates_items_total(self):
        basket = create_basket()

        first_offer = create_product_info(
            price=Decimal("100.00"),
        )
        second_offer = create_product_info(
            price=Decimal("25.50"),
        )

        create_order_item(
            order=basket,
            product_info=first_offer,
            quantity=2,
        )
        create_order_item(
            order=basket,
            product_info=second_offer,
            quantity=1,
        )

        self.assertFalse(basket.is_empty)
        self.assertEqual(basket.items_count, 2)
        self.assertEqual(basket.total_quantity, 3)
        self.assertEqual(basket.total, Decimal("225.50"))
        self.assertEqual(
            basket.calculate_total(),
            Decimal("225.50"),
        )

    def test_placed_order_uses_saved_total(self):
        order = create_placed_order(
            total_amount=Decimal("777.25"),
        )

        self.assertFalse(order.is_basket)
        self.assertTrue(order.is_placed)
        self.assertEqual(order.total, Decimal("777.25"))

    def test_basket_is_unique_for_user(self):
        buyer = create_buyer()
        create_basket(user=buyer)

        duplicate = Order(
            user=buyer,
            status=OrderStatus.BASKET,
            delivery_snapshot={},
            total_amount=None,
            placed_at=None,
        )

        with self.assertRaises(ValidationError):
            duplicate.full_clean()

    def test_order_contact_must_belong_to_user(self):
        first_buyer = create_buyer()
        second_buyer = create_buyer()
        contact = create_contact(user=second_buyer)

        order = create_placed_order(
            user=first_buyer,
            contact=contact,
        )

        with self.assertRaises(ValidationError):
            order.full_clean()

    def test_placed_order_requires_delivery_snapshot(self):
        order = create_placed_order()
        order.delivery_snapshot = {}

        with self.assertRaises(ValidationError):
            order.full_clean()

    def test_supplier_status_summary_and_fulfillment_amount(self):
        order = create_placed_order()

        confirmed = create_supplier_order(
            order=order,
            status=SupplierOrderStatus.CONFIRMED,
            total_amount=Decimal("700.00"),
        )
        canceled = create_supplier_order(
            order=order,
            status=SupplierOrderStatus.CANCELED,
            total_amount=Decimal("250.00"),
        )

        summary = order.get_supplier_status_summary()

        self.assertEqual(
            summary.status,
            OrderStatus.CONFIRMED,
        )
        self.assertTrue(summary.is_partially_canceled)
        self.assertTrue(order.is_partially_canceled)
        self.assertEqual(
            order.fulfillment_amount,
            Decimal("700.00"),
        )
        self.assertEqual(
            confirmed.total_amount,
            Decimal("700.00"),
        )
        self.assertEqual(
            canceled.total_amount,
            Decimal("250.00"),
        )

    def test_supplier_status_summary_is_unavailable_for_basket(self):
        basket = create_basket()

        with self.assertRaises(ValueError):
            basket.get_supplier_status_summary()

    def test_placed_order_without_suppliers_has_no_fulfillment_amount(self):
        order = create_placed_order()

        with self.assertRaises(ValueError):
            order.fulfillment_amount

    def test_basket_fulfillment_amount_uses_current_items(self):
        basket = create_basket()
        offer = create_product_info(
            price=Decimal("125.00"),
        )

        create_order_item(
            order=basket,
            product_info=offer,
            quantity=2,
        )

        self.assertEqual(
            basket.fulfillment_amount,
            Decimal("250.00"),
        )


class SupplierOrderModelTests(TestCase):
    def test_supplier_order_properties(self):
        order = create_placed_order()
        shop = create_shop()

        supplier_order = create_supplier_order(
            order=order,
            shop=shop,
            total_amount=Decimal("999.00"),
        )

        first_offer = create_product_info(
            shop=shop,
            price=Decimal("100.00"),
        )
        second_offer = create_product_info(
            shop=shop,
            price=Decimal("50.00"),
        )

        create_order_item(
            order=order,
            supplier_order=supplier_order,
            product_info=first_offer,
            quantity=2,
        )
        create_order_item(
            order=order,
            supplier_order=supplier_order,
            product_info=second_offer,
            quantity=1,
        )

        self.assertFalse(supplier_order.is_empty)
        self.assertEqual(supplier_order.items_count, 2)
        self.assertEqual(supplier_order.total_quantity, 3)
        self.assertEqual(supplier_order.total, Decimal("999.00"))
        self.assertEqual(
            supplier_order.calculate_total(),
            Decimal("250.00"),
        )

    def test_supplier_order_status_helpers(self):
        supplier_order = create_supplier_order(
            order=create_placed_order(),
            status=SupplierOrderStatus.NEW,
        )

        self.assertFalse(supplier_order.is_final)
        self.assertTrue(supplier_order.can_be_canceled)
        self.assertTrue(
            supplier_order.can_transition_to(
                SupplierOrderStatus.CONFIRMED,
            )
        )

        supplier_order.status = SupplierOrderStatus.DELIVERED

        self.assertTrue(supplier_order.is_final)
        self.assertFalse(supplier_order.can_be_canceled)

    def test_supplier_order_cannot_belong_to_basket(self):
        basket = create_basket()
        shop = create_shop()

        supplier_order = SupplierOrder(
            order=basket,
            shop=shop,
            shop_name=shop.name,
            status=SupplierOrderStatus.NEW,
            total_amount=Decimal("100.00"),
        )

        with self.assertRaises(ValidationError):
            supplier_order.full_clean()

    def test_supplier_order_shop_name_cannot_be_blank(self):
        supplier_order = SupplierOrder(
            order=create_placed_order(),
            shop=create_shop(),
            shop_name="   ",
            status=SupplierOrderStatus.NEW,
            total_amount=Decimal("100.00"),
        )

        with self.assertRaises(ValidationError):
            supplier_order.full_clean()

    def test_supplier_order_shop_is_unique_inside_order(self):
        order = create_placed_order()
        shop = create_shop()

        create_supplier_order(
            order=order,
            shop=shop,
        )

        duplicate = SupplierOrder(
            order=order,
            shop=shop,
            shop_name=shop.name,
            status=SupplierOrderStatus.NEW,
            total_amount=Decimal("100.00"),
        )

        with self.assertRaises(ValidationError):
            duplicate.full_clean()


class OrderItemModelTests(TestCase):
    def test_line_total(self):
        item = create_order_item(
            order=create_basket(),
            product_info=create_product_info(
                price=Decimal("37.50"),
            ),
            quantity=4,
        )

        self.assertEqual(
            item.line_total,
            Decimal("150.00"),
        )

    def test_basket_item_cannot_have_supplier_order(self):
        basket = create_basket()
        other_order = create_placed_order()
        supplier_order = create_supplier_order(
            order=other_order,
        )

        item = create_order_item(
            order=basket,
            supplier_order=supplier_order,
        )

        with self.assertRaises(ValidationError):
            item.full_clean()

    def test_placed_item_supplier_order_must_belong_to_same_order(self):
        first_order = create_placed_order()
        second_order = create_placed_order()
        supplier_order = create_supplier_order(
            order=second_order,
        )

        item = create_order_item(
            order=first_order,
            supplier_order=supplier_order,
        )

        with self.assertRaises(ValidationError):
            item.full_clean()

    def test_offer_must_belong_to_supplier_shop(self):
        order = create_placed_order()
        supplier_shop = create_shop()
        another_shop = create_shop()

        supplier_order = create_supplier_order(
            order=order,
            shop=supplier_shop,
        )
        wrong_offer = create_product_info(
            shop=another_shop,
        )

        item = create_order_item(
            order=order,
            supplier_order=supplier_order,
            product_info=wrong_offer,
        )

        with self.assertRaises(ValidationError):
            item.full_clean()

    def test_same_offer_cannot_be_added_twice_to_order(self):
        basket = create_basket()
        offer = create_product_info()

        create_order_item(
            order=basket,
            product_info=offer,
        )

        duplicate = OrderItem(
            order=basket,
            product_info=offer,
            quantity=1,
            unit_price=offer.price,
            product_name=offer.product.name,
            shop_name=offer.shop.name,
            product_model=offer.model,
            external_id=str(offer.external_id),
        )

        with self.assertRaises(ValidationError):
            duplicate.full_clean()

    def test_order_item_quantity_must_be_positive(self):
        item = create_order_item(
            order=create_basket(),
        )
        item.quantity = 0

        with self.assertRaises(ValidationError):
            item.full_clean()


class OrderHistoryModelTests(TestCase):
    def test_order_history_rejects_unchanged_status(self):
        order = create_placed_order()

        history = OrderStatusHistory(
            order=order,
            previous_status=OrderStatus.NEW,
            new_status=OrderStatus.NEW,
        )

        with self.assertRaises(ValidationError):
            history.full_clean()

    def test_order_history_accepts_status_change(self):
        order = create_placed_order()

        history = OrderStatusHistory(
            order=order,
            previous_status=OrderStatus.BASKET,
            new_status=OrderStatus.NEW,
        )

        history.full_clean()

    def test_supplier_history_accepts_valid_transition(self):
        supplier_order = create_supplier_order(
            order=create_placed_order(),
        )

        initial = SupplierOrderStatusHistory(
            supplier_order=supplier_order,
            previous_status=None,
            new_status=SupplierOrderStatus.NEW,
        )
        initial.full_clean()

        transition = SupplierOrderStatusHistory(
            supplier_order=supplier_order,
            previous_status=SupplierOrderStatus.NEW,
            new_status=SupplierOrderStatus.CONFIRMED,
        )
        transition.full_clean()

    def test_supplier_history_rejects_invalid_transition(self):
        supplier_order = create_supplier_order(
            order=create_placed_order(),
        )

        history = SupplierOrderStatusHistory(
            supplier_order=supplier_order,
            previous_status=SupplierOrderStatus.NEW,
            new_status=SupplierOrderStatus.DELIVERED,
        )

        with self.assertRaises(ValidationError):
            history.full_clean()

    def test_supplier_history_initial_status_must_be_new(self):
        supplier_order = create_supplier_order(
            order=create_placed_order(),
        )

        history = SupplierOrderStatusHistory(
            supplier_order=supplier_order,
            previous_status=None,
            new_status=SupplierOrderStatus.CONFIRMED,
        )

        with self.assertRaises(ValidationError):
            history.full_clean()

    def test_supplier_order_has_only_one_initial_history_record(self):
        supplier_order = create_supplier_order(
            order=create_placed_order(),
        )

        create_supplier_order_history(
            supplier_order=supplier_order,
            previous_status=None,
            new_status=SupplierOrderStatus.NEW,
        )

        duplicate = SupplierOrderStatusHistory(
            supplier_order=supplier_order,
            previous_status=None,
            new_status=SupplierOrderStatus.NEW,
        )

        with self.assertRaises(ValidationError):
            duplicate.full_clean()
