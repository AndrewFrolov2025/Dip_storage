"""Проверки реальных URL и записи данных через API заказов."""

from decimal import Decimal

from rest_framework.test import APITestCase

from orders.models import Order, SupplierOrder
from orders.services import add_item, checkout
from orders.tests.factories import (
    create_buyer, create_contact, create_product_info, create_supplier,
)


BASKET = "/api/v1/basket/"
ITEMS = BASKET + "items/"
ORDERS = "/api/v1/orders/"
SUPPLIER = "/api/v1/supplier/orders/"


def ids(response):
    data = response.data
    if isinstance(data, dict):
        data = data["results"]
    return [entry["id"] for entry in data]


class OrdersApiTests(APITestCase):
    """Права, переходы и согласованность частей заказа."""

    def setUp(self):
        self.buyer = create_buyer()
        self.contact = create_contact(user=self.buyer)
        self.offer = create_product_info(quantity=5)
        self.login_as(self.buyer)

    def login_as(self, user):
        self.client.force_authenticate(user=user)

    def add(self, offer=None):
        return add_item(user=self.buyer, product_info_id=(offer or self.offer).pk, quantity=2)

    def place(self, multiple=False):
        self.add()
        if multiple:
            self.add(create_product_info())
        return checkout(user=self.buyer, contact_id=self.contact.pk)

    def post_order(self, **changes):
        data = {"contact_id": self.contact.pk, **changes}
        return self.client.post(ORDERS, data, format="json")

    def advance(self, part, target):
        self.login_as(part.shop.user)
        return self.client.patch(
            f"{SUPPLIER}{part.pk}/status/", {"status": target}, format="json",
        )

    def test_anonymous(self):
        self.login_as(None)
        for path in (BASKET, ORDERS, SUPPLIER):
            with self.subTest(path=path):
                self.assertIn(self.client.get(path).status_code, (401, 403))

    def test_empty_get_does_not_create(self):
        self.assertEqual(self.client.get(BASKET).data["items"], [])
        self.assertFalse(Order.objects.exists())

    def test_item_lifecycle(self):
        data = {"product_info_id": self.offer.pk, "quantity": 1}
        for n in (1, 2):
            response = self.client.post(ITEMS, data, format="json")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data["quantity"], n)
        path = f'{ITEMS}{response.data["id"]}/'
        self.assertEqual(self.client.patch(path, {"quantity": 3}, format="json").status_code, 200)
        self.assertEqual(Decimal(self.client.get(BASKET).data["total"]), 3000)
        self.assertEqual(self.client.delete(path).status_code, 204)
        self.assertEqual(self.client.delete(path).status_code, 404)

    def test_foreign_item(self):
        item = self.add()
        self.login_as(create_buyer())
        path = f"{ITEMS}{item.pk}/"
        self.assertEqual(self.client.delete(path).status_code, 404)
        self.assertEqual(self.client.patch(path, {"quantity": 1}, format="json").status_code, 404)
        item.refresh_from_db()
        self.assertEqual(item.quantity, 2)

    def test_quantity_and_stock(self):
        for quantity, expected in ((0, 400), (-1, 400), (True, 400), (6, 409)):
            data = {"product_info_id": self.offer.pk, "quantity": quantity}
            self.assertEqual(self.client.post(ITEMS, data, format="json").status_code, expected)
        self.assertFalse(Order.objects.exists())

    def test_empty_checkout(self):
        response = self.post_order()
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "empty_basket")

    def test_price_conflict(self):
        item = self.add()
        self.offer.price = Decimal("900.00")
        self.offer.save(update_fields=["price"])
        data = {"product_info_id": self.offer.pk, "quantity": 1}
        self.assertEqual(self.client.post(ITEMS, data, format="json").status_code, 409)
        self.assertEqual(self.post_order().status_code, 409)
        item.refresh_from_db()
        self.assertEqual(item.quantity, 2)
        self.assertEqual(item.order.status, "basket")

    def test_invalid_checkout(self):
        item = self.add()
        other = create_contact()
        for data in ({"contact_id": other.pk}, {"basket_id": item.order_id}, {"status": "sent"}):
            self.assertEqual(self.post_order(**data).status_code, 400)
        self.assertFalse(SupplierOrder.objects.exists())

    def test_checkout_two_shops(self):
        self.add()
        self.add(create_product_info())
        response = self.post_order(comment="До 18:00")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["status"], "new")
        self.assertEqual(response.data["comment"], "До 18:00")
        self.assertEqual(len(response.data["supplier_orders"]), 2)
        self.assertEqual(Decimal(response.data["total"]), 4000)
        self.assertEqual(len(response.data["status_history"]), 1)
        self.assertEqual(self.post_order().status_code, 400)

    def test_list_and_detail_visibility(self):
        order = self.place()
        basket = self.add().order
        self.assertEqual(ids(self.client.get(ORDERS)), [order.pk])
        self.assertEqual(self.client.get(f"{ORDERS}{basket.pk}/").status_code, 404)
        self.login_as(create_buyer())
        self.assertEqual(ids(self.client.get(ORDERS)), [])
        self.assertEqual(self.client.get(f"{ORDERS}{order.pk}/").status_code, 404)
        self.assertEqual(self.client.post(f"{ORDERS}{order.pk}/cancel/").status_code, 404)
        self.login_as(create_buyer(is_staff=True))
        self.assertEqual(ids(self.client.get(ORDERS)), [order.pk])

    def test_forbidden_direct_patch(self):
        order = self.place()
        path = f"{ORDERS}{order.pk}/"
        self.assertEqual(self.client.patch(path, {"status": "sent"}, format="json").status_code, 405)
        self.assertEqual(self.client.patch(path + "status/", {}, format="json").status_code, 403)

    def test_cancel_all(self):
        order = self.place(True)
        path = f"{ORDERS}{order.pk}/cancel/"
        self.assertEqual(self.client.post(path).status_code, 200)
        self.assertEqual(order.supplier_orders.filter(status="canceled").count(), 2)
        self.assertEqual(order.status_history.filter(new_status="canceled").count(), 1)
        self.assertEqual(self.client.post(path).status_code, 409)

    def test_supplier_isolation(self):
        order = self.place(True)
        a, b = order.supplier_orders.order_by("pk")
        self.assertEqual(self.client.get(SUPPLIER).status_code, 403)
        self.login_as(a.shop.user)
        self.assertEqual(ids(self.client.get(SUPPLIER)), [a.pk])
        self.assertEqual(self.client.get(f"{SUPPLIER}{b.pk}/").status_code, 404)
        response = self.client.patch(f"{SUPPLIER}{b.pk}/status/", {"status": "confirmed"}, format="json")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.client.get(ORDERS).status_code, 403)
        self.assertEqual(self.client.get(BASKET).status_code, 403)
        self.login_as(create_supplier())
        self.assertEqual(ids(self.client.get(SUPPLIER)), [])

    def test_aggregate_status(self):
        order = self.place(True)
        first, second = order.supplier_orders.order_by("pk")
        self.assertEqual(self.advance(first, "sent").status_code, 409)
        self.assertEqual(self.advance(first, "confirmed").status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.status, "new")
        self.assertEqual(self.advance(second, "canceled").status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.status, "confirmed")
        self.assertEqual(order.status_history.count(), 2)

    def test_sent_part_blocks_cancellation(self):
        order = self.place(True)
        part = order.supplier_orders.first()
        for target in ("confirmed", "assembled", "sent"):
            self.assertEqual(self.advance(part, target).status_code, 200)
        self.login_as(self.buyer)
        response = self.client.post(f"{ORDERS}{order.pk}/cancel/")
        self.assertEqual(response.status_code, 409)
        self.assertFalse(order.supplier_orders.filter(status="canceled").exists())

    def test_staff_status(self):
        order = self.place(True)
        self.login_as(create_buyer(is_staff=True))
        path = f"{ORDERS}{order.pk}/status/"
        for target, expected in (("basket", 400), ("sent", 409), ("confirmed", 200)):
            response = self.client.patch(path, {"status": target}, format="json")
            self.assertEqual(response.status_code, expected)
        self.assertEqual(order.supplier_orders.filter(status="confirmed").count(), 2)
        order.refresh_from_db()
        self.assertEqual(order.status, "confirmed")
