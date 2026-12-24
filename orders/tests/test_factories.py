"""
Проверка фабрик тестовых данных приложения orders.
"""

from decimal import Decimal

from django.test import TestCase

from products.models import ShopCategory

from orders.states import (
    OrderStatus,
    SupplierOrderStatus,
)

from .factories import (
    build_delivery_snapshot,
    create_basket,
    create_buyer,
    create_category,
    create_contact,
    create_order_history,
    create_order_item,
    create_placed_order,
    create_product,
    create_product_info,
    create_shop,
    create_shop_category,
    create_supplier,
    create_supplier_order,
    create_supplier_order_history,
)


class OrderFactoriesTests(TestCase):
    """Проверка создания связанных тестовых объектов."""

    def test_create_distinct_buyers(self):
        """Фабрика создаёт разных активных покупателей."""

        first_buyer = create_buyer()
        second_buyer = create_buyer()

        self.assertNotEqual(
            first_buyer.pk,
            second_buyer.pk,
        )

        self.assertNotEqual(
            first_buyer.email,
            second_buyer.email,
        )

        self.assertEqual(first_buyer.type, "buyer")
        self.assertTrue(first_buyer.is_active)

        self.assertFalse(
            first_buyer.has_usable_password()
        )

    def test_create_supplier_and_shop(self):
        """Магазин принадлежит пользователю-поставщику."""

        supplier = create_supplier()

        shop = create_shop(
            user=supplier,
        )

        self.assertEqual(supplier.type, "shop")
        self.assertTrue(supplier.is_active)

        self.assertEqual(shop.user, supplier)
        self.assertTrue(shop.state)

    def test_create_contact_for_buyer(self):
        """Контакт создаётся для указанного покупателя."""

        buyer = create_buyer()

        contact = create_contact(
            user=buyer,
        )

        self.assertEqual(contact.user, buyer)
        self.assertEqual(contact.email, buyer.email)
        self.assertTrue(contact.city)
        self.assertTrue(contact.street)
        self.assertTrue(contact.house)

    def test_delivery_snapshot_is_independent(self):
        """Снимок не изменяется вместе с контактом."""

        contact = create_contact(
            city="Москва",
        )

        snapshot = build_delivery_snapshot(
            contact
        )

        contact.city = "Казань"
        contact.save(update_fields=["city"])

        self.assertEqual(
            snapshot["city"],
            "Москва",
        )

        self.assertEqual(
            contact.city,
            "Казань",
        )

    def test_create_shop_category(self):
        """Фабрика связывает магазин с категорией."""

        shop = create_shop()
        category = create_category()

        relation = create_shop_category(
            shop=shop,
            category=category,
        )

        self.assertEqual(relation.shop, shop)

        self.assertEqual(
            relation.category,
            category,
        )

        self.assertGreater(
            relation.external_id,
            0,
        )

        self.assertTrue(
            category.shops.filter(
                pk=shop.pk,
            ).exists()
        )

    def test_create_product_info(self):
        """Предложение связано с товаром и магазином."""

        shop = create_shop()
        category = create_category()

        product = create_product(
            category=category,
        )

        offer = create_product_info(
            shop=shop,
            product=product,
            price=Decimal("1250.50"),
            quantity=25,
        )

        self.assertEqual(offer.shop, shop)
        self.assertEqual(offer.product, product)

        self.assertEqual(
            offer.price,
            Decimal("1250.50"),
        )

        self.assertEqual(offer.quantity, 25)
        self.assertTrue(offer.is_active)

        self.assertTrue(
            ShopCategory.objects.filter(
                shop=shop,
                category=category,
            ).exists()
        )

    def test_product_info_reuses_shop_category(self):
        """Повторно не создаётся существующая связь."""

        shop = create_shop()
        category = create_category()

        first_product = create_product(
            category=category,
        )

        second_product = create_product(
            category=category,
        )

        first_offer = create_product_info(
            shop=shop,
            product=first_product,
        )

        second_offer = create_product_info(
            shop=shop,
            product=second_product,
        )

        self.assertNotEqual(
            first_offer.external_id,
            second_offer.external_id,
        )

        self.assertEqual(
            ShopCategory.objects.filter(
                shop=shop,
                category=category,
            ).count(),
            1,
        )

    def test_create_basket(self):
        """Корзина создаётся без данных оформления."""

        buyer = create_buyer()

        basket = create_basket(
            user=buyer,
        )

        self.assertEqual(basket.user, buyer)

        self.assertEqual(
            basket.status,
            OrderStatus.BASKET,
        )

        self.assertIsNone(basket.total_amount)
        self.assertIsNone(basket.placed_at)
        self.assertEqual(basket.delivery_snapshot, {})

        basket.full_clean()

    def test_create_placed_order(self):
        """Оформленный заказ содержит данные доставки."""

        buyer = create_buyer()

        contact = create_contact(
            user=buyer,
        )

        order = create_placed_order(
            user=buyer,
            contact=contact,
            total_amount=Decimal("2500.00"),
        )

        self.assertEqual(order.user, buyer)
        self.assertEqual(order.contact, contact)

        self.assertEqual(
            order.status,
            OrderStatus.NEW,
        )

        self.assertEqual(
            order.total_amount,
            Decimal("2500.00"),
        )

        self.assertIsNotNone(order.placed_at)

        self.assertEqual(
            order.delivery_snapshot["email"],
            contact.email,
        )

        order.full_clean()

    def test_create_basket_item(self):
        """Позиция корзины не имеет заказа поставщика."""

        basket = create_basket()

        offer = create_product_info(
            price=Decimal("1500.00"),
        )

        item = create_order_item(
            order=basket,
            product_info=offer,
            quantity=2,
        )

        self.assertEqual(item.order, basket)
        self.assertEqual(item.product_info, offer)
        self.assertIsNone(item.supplier_order)

        self.assertEqual(
            item.unit_price,
            Decimal("1500.00"),
        )

        self.assertEqual(
            item.product_name,
            offer.product.name,
        )

        self.assertEqual(
            item.shop_name,
            offer.shop.name,
        )

        self.assertEqual(
            item.product_model,
            offer.model,
        )

        self.assertEqual(
            item.external_id,
            str(offer.external_id),
        )

        item.full_clean()

    def test_create_supplier_order_and_item(self):
        """Позиция относится к правильному поставщику."""

        order = create_placed_order(
            total_amount=Decimal("2000.00"),
        )

        shop = create_shop()

        supplier_order = create_supplier_order(
            order=order,
            shop=shop,
            total_amount=Decimal("2000.00"),
        )

        item = create_order_item(
            order=order,
            supplier_order=supplier_order,
            quantity=2,
        )

        self.assertEqual(
            supplier_order.order,
            order,
        )

        self.assertEqual(
            supplier_order.shop,
            shop,
        )

        self.assertEqual(
            supplier_order.status,
            SupplierOrderStatus.NEW,
        )

        self.assertEqual(
            item.supplier_order,
            supplier_order,
        )

        self.assertEqual(
            item.product_info.shop,
            shop,
        )

        supplier_order.full_clean()
        item.full_clean()

    def test_create_order_histories(self):
        """Создаются записи обоих видов истории."""

        order = create_placed_order()

        supplier_order = create_supplier_order(
            order=order,
        )

        order_history = create_order_history(
            order=order,
            previous_status=OrderStatus.BASKET,
            new_status=OrderStatus.NEW,
            changed_by=order.user,
        )

        supplier_history = (
            create_supplier_order_history(
                supplier_order=supplier_order,
                changed_by=order.user,
            )
        )

        self.assertEqual(
            order_history.order,
            order,
        )

        self.assertEqual(
            order_history.previous_status,
            OrderStatus.BASKET,
        )

        self.assertEqual(
            order_history.new_status,
            OrderStatus.NEW,
        )

        self.assertEqual(
            supplier_history.supplier_order,
            supplier_order,
        )

        self.assertIsNone(
            supplier_history.previous_status
        )

        self.assertEqual(
            supplier_history.new_status,
            SupplierOrderStatus.NEW,
        )

        order_history.full_clean()
        supplier_history.full_clean()

    def test_create_order_with_multiple_suppliers(self):
        """Создаётся заказ с двумя независимыми поставщиками."""

        order = create_placed_order(
            total_amount=Decimal("3500.00"),
        )

        first_shop = create_shop()
        second_shop = create_shop()

        first_offer = create_product_info(
            shop=first_shop,
            price=Decimal("1000.00"),
        )

        second_offer = create_product_info(
            shop=second_shop,
            price=Decimal("1500.00"),
        )

        first_supplier_order = create_supplier_order(
            order=order,
            shop=first_shop,
            total_amount=Decimal("2000.00"),
        )

        second_supplier_order = create_supplier_order(
            order=order,
            shop=second_shop,
            total_amount=Decimal("1500.00"),
        )

        first_item = create_order_item(
            order=order,
            supplier_order=first_supplier_order,
            product_info=first_offer,
            quantity=2,
        )

        second_item = create_order_item(
            order=order,
            supplier_order=second_supplier_order,
            product_info=second_offer,
            quantity=1,
        )

        self.assertEqual(
            order.supplier_orders.count(),
            2,
        )

        self.assertEqual(
            order.items.count(),
            2,
        )

        self.assertEqual(
            first_supplier_order.items.count(),
            1,
        )

        self.assertEqual(
            second_supplier_order.items.count(),
            1,
        )

        self.assertEqual(
            first_item.line_total,
            Decimal("2000.00"),
        )

        self.assertEqual(
            second_item.line_total,
            Decimal("1500.00"),
        )

        self.assertEqual(
            order.calculate_total(),
            Decimal("3500.00"),
        )

        order.full_clean()

        first_supplier_order.full_clean()
        second_supplier_order.full_clean()

        first_item.full_clean()
        second_item.full_clean()