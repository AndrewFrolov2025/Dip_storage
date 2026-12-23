from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase

from .models import (
    Category,
    Parameter,
    Product,
    ProductInfo,
    Shop,
)

class ProductInfoAvailabilityTests(SimpleTestCase):
    """Тестирование доступности предложений поставщиков."""

    def setUp(self):
        """Подготовка тестовых объектов без записи в БД."""

        self.shop = Shop(
            name="Тестовый магазин",
            state=True,
        )

        self.product_info = ProductInfo(
            shop=self.shop,
            external_id=10001,
            price=Decimal("1000.00"),
            quantity=10,
            is_active=True,
        )

    def test_available_product(self):
        """Активный товар с остатком доступен."""

        self.assertTrue(
            self.product_info.is_available,
        )

    def test_inactive_product(self):
        """Неактивное предложение недоступно."""

        self.product_info.is_active = False

        self.assertFalse(
            self.product_info.is_available,
        )

    def test_zero_quantity(self):
        """Товар с нулевым остатком недоступен."""

        self.product_info.quantity = 0

        self.assertFalse(
            self.product_info.is_available,
        )

    def test_disabled_shop(self):
        """Магазин с отключённым приёмом заказов."""

        self.shop.state = False

        self.assertFalse(
            self.product_info.is_available,
        )

    def test_enough_quantity(self):
        """Проверка достаточного количества товара."""

        self.assertTrue(
            self.product_info.has_enough_quantity(5),
        )

    def test_exact_quantity(self):
        """Допускается заказ всего доступного остатка."""

        self.assertTrue(
            self.product_info.has_enough_quantity(10),
        )

    def test_insufficient_quantity(self):
        """Запрошено больше товара, чем есть на складе."""

        self.assertFalse(
            self.product_info.has_enough_quantity(11),
        )

    def test_invalid_quantity(self):
        """Проверка недопустимых значений количества."""

        invalid_values = (
            0,
            -1,
            -100,
            None,
            "5",
            1.5,
            True,
            False,
        )

        for value in invalid_values:
            with self.subTest(value=value):
                self.assertFalse(
                    self.product_info.has_enough_quantity(
                        value
                    ),
                )


class ProductInfoPriceTests(SimpleTestCase):
    """Проверка валидации денежных значений."""

    def test_positive_price(self):
        """Положительная цена разрешена."""

        field = ProductInfo._meta.get_field("price")

        value = field.clean(
            Decimal("1500.50"),
            None,
        )

        self.assertEqual(
            value,
            Decimal("1500.50"),
        )

    def test_zero_price(self):
        """Нулевая цена разрешена моделью."""

        field = ProductInfo._meta.get_field("price")

        value = field.clean(
            Decimal("0.00"),
            None,
        )

        self.assertEqual(
            value,
            Decimal("0.00"),
        )

    def test_negative_price(self):
        """Отрицательная цена запрещена."""

        field = ProductInfo._meta.get_field("price")

        with self.assertRaises(ValidationError):
            field.clean(
                Decimal("-100.00"),
                None,
            )

    def test_negative_rrc_price(self):
        """Отрицательная рекомендованная цена запрещена."""

        field = ProductInfo._meta.get_field("price_rrc")

        with self.assertRaises(ValidationError):
            field.clean(
                Decimal("-100.00"),
                None,
            )

class ProductModelTests(TestCase):
    """Тестирование модели товара."""

    @classmethod
    def setUpTestData(cls):
        """Создание тестовых данных."""

        cls.category = Category.objects.create(
            name="Смартфоны",
        )

        cls.product = Product.objects.create(
            name="Тестовый смартфон",
            description="Описание тестового товара",
            category=cls.category,
        )

    def test_product_creation(self):
        """Проверка создания товара."""

        self.assertEqual(
            Product.objects.count(),
            1,
        )

    def test_product_name(self):
        """Проверка наименования товара."""

        self.assertEqual(
            self.product.name,
            "Тестовый смартфон",
        )

    def test_product_category(self):
        """Проверка категории товара."""

        self.assertEqual(
            self.product.category,
            self.category,
        )

    def test_product_string_representation(self):
        """Проверка строкового представления."""

        self.assertEqual(
            str(self.product),
            "Тестовый смартфон",
        )

    def test_category_reverse_relation(self):
        """Проверка обратной связи категории с товарами."""

        self.assertEqual(
            self.category.products.count(),
            1,
        )

class ParameterModelTests(TestCase):
    """Тестирование справочника характеристик."""

    @classmethod
    def setUpTestData(cls):
        """Создание тестовой характеристики."""

        cls.parameter = Parameter.objects.create(
            name="Цвет",
        )

    def test_parameter_creation(self):
        """Проверка создания характеристики."""

        self.assertEqual(
            Parameter.objects.count(),
            1,
        )

    def test_parameter_string_representation(self):
        """Проверка строкового представления."""

        self.assertEqual(
            str(self.parameter),
            "Цвет",
        )

    def test_duplicate_parameter(self):
        """Запрет создания одинаковых характеристик."""

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Parameter.objects.create(
                    name="Цвет",
                )

    def test_get_or_create_existing_parameter(self):
        """Повторное получение существующей характеристики."""

        parameter, created = Parameter.objects.get_or_create(
            name="Цвет",
        )

        self.assertFalse(created)

        self.assertEqual(
            parameter.pk,
            self.parameter.pk,
        )