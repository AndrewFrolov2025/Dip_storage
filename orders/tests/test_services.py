from decimal import Decimal

from django.test import TestCase

from orders.exceptions import (
    EmptyBasketError,
    InvalidDeliveryContactError,
    OrderPriceChangedError,
)
from orders.models import OrderItem
from orders.services import (
    add_item,
    checkout,
    get_or_create_basket,
    remove_item,
    set_item_quantity,
)
from orders.states import OrderStatus, SupplierOrderStatus

from .factories import (
    create_buyer,
    create_contact,
    create_product_info,
    create_shop,
)


class OrderServiceTests(TestCase):
    def setUp(self):
        self.user = create_buyer()
        self.contact = create_contact(user=self.user)

    def test_get_or_create_basket_returns_one_basket(self):
        first = get_or_create_basket(self.user)
        second = get_or_create_basket(self.user)

        self.assertEqual(first.pk, second.pk)
        self.assertEqual(
            self.user.orders.filter(
                status=OrderStatus.BASKET,
            ).count(),
            1,
        )

    def test_add_item_creates_item_and_increments_quantity(self):
        offer = create_product_info(
            price=Decimal("125.50"),
            quantity=10,
        )

        first_item = add_item(
            user=self.user,
            product_info_id=offer.pk,
            quantity=2,
        )
        second_item = add_item(
            user=self.user,
            product_info_id=offer.pk,
            quantity=3,
        )

        self.assertEqual(first_item.pk, second_item.pk)

        item = OrderItem.objects.get(pk=first_item.pk)

        self.assertEqual(item.quantity, 5)
        self.assertEqual(item.unit_price, Decimal("125.50"))
        self.assertEqual(item.line_total, Decimal("627.50"))

    def test_set_item_quantity_changes_exact_quantity(self):
        offer = create_product_info(quantity=20)

        item = add_item(
            user=self.user,
            product_info_id=offer.pk,
            quantity=2,
        )

        changed = set_item_quantity(
            user=self.user,
            item_id=item.pk,
            quantity=7,
        )

        self.assertEqual(changed.quantity, 7)

    def test_remove_item_deletes_position(self):
        offer = create_product_info()

        item = add_item(
            user=self.user,
            product_info_id=offer.pk,
            quantity=1,
        )

        remove_item(
            user=self.user,
            item_id=item.pk,
        )

        self.assertFalse(
            OrderItem.objects.filter(pk=item.pk).exists()
        )

    def test_checkout_groups_items_by_supplier(self):
        first_offer = create_product_info(
            price=Decimal("125.50"),
            quantity=20,
        )

        second_shop = create_shop()

        second_offer = create_product_info(
            shop=second_shop,
            price=Decimal("80.00"),
            quantity=20,
        )

        add_item(
            user=self.user,
            product_info_id=first_offer.pk,
            quantity=2,
        )
        add_item(
            user=self.user,
            product_info_id=second_offer.pk,
            quantity=3,
        )

        order = checkout(
            user=self.user,
            contact_id=self.contact.pk,
            comment="Позвонить перед доставкой",
        )

        self.assertEqual(order.status, OrderStatus.NEW)
        self.assertEqual(order.total, Decimal("491.00"))
        self.assertEqual(order.supplier_orders.count(), 2)

        self.assertEqual(
            order.items.filter(
                supplier_order__isnull=False,
            ).count(),
            2,
        )

        self.assertEqual(
            order.delivery_snapshot["city"],
            self.contact.city,
        )

    def test_checkout_creates_supplier_status_history(self):
        offer = create_product_info()

        add_item(
            user=self.user,
            product_info_id=offer.pk,
            quantity=1,
        )

        order = checkout(
            user=self.user,
            contact_id=self.contact.pk,
        )

        supplier_order = order.supplier_orders.get()

        self.assertEqual(
            supplier_order.status,
            SupplierOrderStatus.NEW,
        )
        self.assertEqual(
            supplier_order.status_history.count(),
            1,
        )

    def test_checkout_rejects_empty_basket(self):
        with self.assertRaises(EmptyBasketError):
            checkout(
                user=self.user,
                contact_id=self.contact.pk,
            )

    def test_checkout_rejects_foreign_contact(self):
        offer = create_product_info()

        add_item(
            user=self.user,
            product_info_id=offer.pk,
            quantity=1,
        )

        another_user = create_buyer()
        foreign_contact = create_contact(user=another_user)

        with self.assertRaises(InvalidDeliveryContactError):
            checkout(
                user=self.user,
                contact_id=foreign_contact.pk,
            )

    def test_checkout_rejects_changed_price(self):
        offer = create_product_info(
            price=Decimal("100.00"),
            quantity=10,
        )

        add_item(
            user=self.user,
            product_info_id=offer.pk,
            quantity=1,
        )

        offer.price = Decimal("120.00")
        offer.save(update_fields=["price"])

        with self.assertRaises(OrderPriceChangedError):
            checkout(
                user=self.user,
                contact_id=self.contact.pk,
            )