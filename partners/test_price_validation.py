"""Автоматические тесты валидатора прайс-листов."""

from copy import deepcopy
from decimal import Decimal

from django.test import SimpleTestCase

from products.models import (
    Category,
    Parameter,
    Product,
    ProductInfo,
    Shop,
)

from .price_validation import (
    MAX_EXTERNAL_ID,
    MAX_PARAMETER_VALUE_LENGTH,
    MAX_QUANTITY,
    PriceDuplicateError,
    PriceFieldError,
    PriceReferenceError,
    PriceStructureError,
    PriceValidationError,
    validate_price_data,
)
from .price_yaml import parse_price_yaml


def make_valid_price_data():
    """Создаёт корректный прайс-лист для тестирования."""

    return {
        "shop": "Магазин электроники",
        "categories": [
            {
                "id": 1,
                "name": "Смартфоны",
            },
        ],
        "goods": [
            {
                "id": 1001,
                "category": 1,
                "model": "Smartphone-X",
                "name": "Смартфон X",
                "price": "15999.90",
                "price_rrc": 17999,
                "quantity": 15,
                "parameters": {
                    "Цвет": "Чёрный",
                    "Память": 128,
                    "NFC": True,
                },
            },
        ],
    }


class PriceValidationBaseTests(SimpleTestCase):
    """Общие вспомогательные методы тестирования."""

    def setUp(self):
        super().setUp()

        self.data = make_valid_price_data()
        self.category = self.data["categories"][0]
        self.product = self.data["goods"][0]

    def assert_validation_error(
        self,
        error_class,
        path,
        *,
        data=None,
    ):
        """Проверяет тип исключения и путь к ошибочному полю."""

        source = self.data if data is None else data

        with self.assertRaises(error_class) as context:
            validate_price_data(source)

        error = context.exception

        self.assertEqual(error.path, path)
        self.assertTrue(error.message)
        self.assertTrue(error.code)

        return error


class PriceValidationValidTests(PriceValidationBaseTests):
    """Проверки корректных прайс-листов."""

    def test_valid_price_data(self):
        result = validate_price_data(self.data)

        self.assertEqual(
            result["shop"],
            "Магазин электроники",
        )

        self.assertEqual(
            len(result["categories"]),
            1,
        )

        self.assertEqual(
            len(result["goods"]),
            1,
        )

    def test_shop_name_is_trimmed(self):
        self.data["shop"] = "  Магазин  "

        result = validate_price_data(self.data)

        self.assertEqual(
            result["shop"],
            "Магазин",
        )

    def test_category_name_is_trimmed(self):
        self.category["name"] = "  Смартфоны  "

        result = validate_price_data(self.data)

        self.assertEqual(
            result["categories"][0]["name"],
            "Смартфоны",
        )

    def test_product_name_is_trimmed(self):
        self.product["name"] = "  Товар  "

        result = validate_price_data(self.data)

        self.assertEqual(
            result["goods"][0]["name"],
            "Товар",
        )

    def test_product_model_is_trimmed(self):
        self.product["model"] = "  Model-X  "

        result = validate_price_data(self.data)

        self.assertEqual(
            result["goods"][0]["model"],
            "Model-X",
        )

    def test_missing_model_uses_empty_string(self):
        del self.product["model"]

        result = validate_price_data(self.data)

        self.assertEqual(
            result["goods"][0]["model"],
            "",
        )

    def test_blank_model_allowed(self):
        self.product["model"] = "   "

        result = validate_price_data(self.data)

        self.assertEqual(
            result["goods"][0]["model"],
            "",
        )

    def test_missing_rrc_uses_none(self):
        del self.product["price_rrc"]

        result = validate_price_data(self.data)

        self.assertIsNone(
            result["goods"][0]["price_rrc"]
        )

    def test_null_rrc_allowed(self):
        self.product["price_rrc"] = None

        result = validate_price_data(self.data)

        self.assertIsNone(
            result["goods"][0]["price_rrc"]
        )

    def test_zero_quantity_allowed(self):
        self.product["quantity"] = 0

        result = validate_price_data(self.data)

        self.assertEqual(
            result["goods"][0]["quantity"],
            0,
        )

    def test_empty_parameters_allowed(self):
        self.product["parameters"] = {}

        result = validate_price_data(self.data)

        self.assertEqual(
            result["goods"][0]["parameters"],
            {},
        )

    def test_multiple_categories(self):
        self.data["categories"].append(
            {
                "id": 2,
                "name": "Ноутбуки",
            }
        )

        result = validate_price_data(self.data)

        self.assertEqual(
            len(result["categories"]),
            2,
        )

    def test_multiple_products(self):
        second_product = deepcopy(self.product)

        second_product["id"] = 1002
        second_product["name"] = "Смартфон Y"

        self.data["goods"].append(second_product)

        result = validate_price_data(self.data)

        self.assertEqual(
            len(result["goods"]),
            2,
        )

    def test_external_ids_preserved(self):
        result = validate_price_data(self.data)

        self.assertEqual(
            result["categories"][0]["id"],
            1,
        )

        self.assertEqual(
            result["goods"][0]["id"],
            1001,
        )

        self.assertEqual(
            result["goods"][0]["category"],
            1,
        )

    def test_source_data_not_modified(self):
        self.data["shop"] = "  Магазин  "

        original_data = deepcopy(self.data)

        validate_price_data(self.data)

        self.assertEqual(
            self.data,
            original_data,
        )

    def test_result_contains_independent_objects(self):
        result = validate_price_data(self.data)

        self.assertIsNot(result, self.data)

        self.assertIsNot(
            result["categories"],
            self.data["categories"],
        )

        self.assertIsNot(
            result["goods"],
            self.data["goods"],
        )

        self.assertIsNot(
            result["goods"][0]["parameters"],
            self.product["parameters"],
        )

    def test_result_changes_do_not_affect_source(self):
        result = validate_price_data(self.data)

        result["goods"][0]["parameters"]["Цвет"] = "Белый"

        self.assertEqual(
            self.product["parameters"]["Цвет"],
            "Чёрный",
        )

    def test_validation_is_idempotent(self):
        first_result = validate_price_data(self.data)

        second_result = validate_price_data(
            first_result
        )

        self.assertEqual(
            first_result,
            second_result,
        )


class PriceValidationStructureTests(PriceValidationBaseTests):
    """Проверки структуры прайс-листа."""

    def test_invalid_root_type(self):
        for value in (None, [], "text", 123, True):
            with self.subTest(value=value):
                with self.assertRaises(
                    PriceStructureError
                ) as context:
                    validate_price_data(value)

                self.assertEqual(
                    context.exception.path,
                    "$",
                )

    def test_empty_root_dictionary(self):
        self.assert_validation_error(
            PriceStructureError,
            "shop",
            data={},
        )

    def test_missing_root_fields(self):
        for field in ("shop", "categories", "goods"):
            with self.subTest(field=field):
                data = make_valid_price_data()

                del data[field]

                self.assert_validation_error(
                    PriceStructureError,
                    field,
                    data=data,
                )

    def test_unknown_root_field(self):
        self.data["unexpected"] = "value"

        self.assert_validation_error(
            PriceStructureError,
            "unexpected",
        )

    def test_non_string_root_key(self):
        self.data[123] = "value"

        self.assert_validation_error(
            PriceStructureError,
            "$",
        )

    def test_categories_must_be_list(self):
        for value in ({}, "text", None, 123, True):
            with self.subTest(value=value):
                self.data["categories"] = value

                self.assert_validation_error(
                    PriceStructureError,
                    "categories",
                )

    def test_empty_categories_rejected(self):
        self.data["categories"] = []

        self.assert_validation_error(
            PriceStructureError,
            "categories",
        )

    def test_category_must_be_dictionary(self):
        self.data["categories"] = ["Смартфоны"]

        self.assert_validation_error(
            PriceStructureError,
            "categories[0]",
        )

    def test_missing_category_fields(self):
        for field in ("id", "name"):
            with self.subTest(field=field):
                data = make_valid_price_data()

                del data["categories"][0][field]

                self.assert_validation_error(
                    PriceStructureError,
                    f"categories[0].{field}",
                    data=data,
                )

    def test_unknown_category_field(self):
        self.category["unexpected"] = "value"

        self.assert_validation_error(
            PriceStructureError,
            "categories[0].unexpected",
        )

    def test_goods_must_be_list(self):
        for value in ({}, "text", None, 123, True):
            with self.subTest(value=value):
                self.data["goods"] = value

                self.assert_validation_error(
                    PriceStructureError,
                    "goods",
                )

    def test_empty_goods_rejected(self):
        self.data["goods"] = []

        self.assert_validation_error(
            PriceStructureError,
            "goods",
        )

    def test_product_must_be_dictionary(self):
        self.data["goods"] = ["Смартфон"]

        self.assert_validation_error(
            PriceStructureError,
            "goods[0]",
        )

    def test_missing_product_fields(self):
        required_fields = (
            "id",
            "category",
            "name",
            "price",
            "quantity",
            "parameters",
        )

        for field in required_fields:
            with self.subTest(field=field):
                data = make_valid_price_data()

                del data["goods"][0][field]

                self.assert_validation_error(
                    PriceStructureError,
                    f"goods[0].{field}",
                    data=data,
                )

    def test_unknown_product_field(self):
        self.product["unexpected"] = "value"

        self.assert_validation_error(
            PriceStructureError,
            "goods[0].unexpected",
        )

    def test_supplier_cannot_set_internal_fields(self):
        fields = (
            "shop",
            "shop_id",
            "product_id",
            "external_id",
            "is_active",
            "created_at",
            "updated_at",
        )

        for field in fields:
            with self.subTest(field=field):
                data = make_valid_price_data()

                data["goods"][0][field] = 1

                self.assert_validation_error(
                    PriceStructureError,
                    f"goods[0].{field}",
                    data=data,
                )


class PriceValidationTextTests(PriceValidationBaseTests):
    """Проверки текстовых полей."""

    def test_invalid_shop_name(self):
        for value in ("", "   ", None, 123, True, []):
            with self.subTest(value=value):
                self.data["shop"] = value

                self.assert_validation_error(
                    PriceFieldError,
                    "shop",
                )

    def test_invalid_category_name(self):
        for value in ("", "   ", None, 123, True, {}):
            with self.subTest(value=value):
                self.category["name"] = value

                self.assert_validation_error(
                    PriceFieldError,
                    "categories[0].name",
                )

    def test_invalid_product_name(self):
        for value in ("", "   ", None, 123, True, []):
            with self.subTest(value=value):
                self.product["name"] = value

                self.assert_validation_error(
                    PriceFieldError,
                    "goods[0].name",
                )

    def test_invalid_product_model(self):
        for value in (None, 123, True, [], {}):
            with self.subTest(value=value):
                self.product["model"] = value

                self.assert_validation_error(
                    PriceFieldError,
                    "goods[0].model",
                )

    def test_shop_max_length(self):
        limit = Shop._meta.get_field("name").max_length

        self.data["shop"] = "А" * limit

        result = validate_price_data(self.data)

        self.assertEqual(
            len(result["shop"]),
            limit,
        )

    def test_shop_length_exceeded(self):
        limit = Shop._meta.get_field("name").max_length

        self.data["shop"] = "А" * (limit + 1)

        self.assert_validation_error(
            PriceFieldError,
            "shop",
        )

    def test_category_length_exceeded(self):
        limit = Category._meta.get_field(
            "name"
        ).max_length

        self.category["name"] = "А" * (limit + 1)

        self.assert_validation_error(
            PriceFieldError,
            "categories[0].name",
        )

    def test_product_name_length_exceeded(self):
        limit = Product._meta.get_field(
            "name"
        ).max_length

        self.product["name"] = "А" * (limit + 1)

        self.assert_validation_error(
            PriceFieldError,
            "goods[0].name",
        )

    def test_product_model_length_exceeded(self):
        limit = ProductInfo._meta.get_field(
            "model"
        ).max_length

        self.product["model"] = "А" * (limit + 1)

        self.assert_validation_error(
            PriceFieldError,
            "goods[0].model",
        )

    def test_null_character_rejected(self):
        self.product["name"] = "Товар\x00Название"

        self.assert_validation_error(
            PriceFieldError,
            "goods[0].name",
        )

    def test_invalid_unicode_rejected(self):
        self.product["name"] = "Товар\ud800"

        self.assert_validation_error(
            PriceFieldError,
            "goods[0].name",
        )

    def test_unicode_text_allowed(self):
        self.product["name"] = "Смартфон 日本語 №1"

        result = validate_price_data(self.data)

        self.assertEqual(
            result["goods"][0]["name"],
            "Смартфон 日本語 №1",
        )


class PriceValidationIntegerTests(PriceValidationBaseTests):
    """Проверки идентификаторов и складских остатков."""

    def test_invalid_category_id(self):
        values = (
            0,
            -1,
            True,
            False,
            "1",
            1.5,
            None,
            [],
            {},
        )

        for value in values:
            with self.subTest(value=value):
                self.category["id"] = value

                self.assert_validation_error(
                    PriceFieldError,
                    "categories[0].id",
                )

    def test_invalid_product_id(self):
        values = (
            0,
            -1,
            True,
            False,
            "1001",
            1.5,
            None,
            [],
            {},
        )

        for value in values:
            with self.subTest(value=value):
                self.product["id"] = value

                self.assert_validation_error(
                    PriceFieldError,
                    "goods[0].id",
                )

    def test_invalid_category_reference_type(self):
        values = (
            0,
            -1,
            True,
            False,
            "1",
            1.5,
            None,
        )

        for value in values:
            with self.subTest(value=value):
                self.product["category"] = value

                self.assert_validation_error(
                    PriceFieldError,
                    "goods[0].category",
                )

    def test_maximum_category_id(self):
        self.category["id"] = MAX_EXTERNAL_ID
        self.product["category"] = MAX_EXTERNAL_ID

        result = validate_price_data(self.data)

        self.assertEqual(
            result["categories"][0]["id"],
            MAX_EXTERNAL_ID,
        )

    def test_maximum_product_id(self):
        self.product["id"] = MAX_EXTERNAL_ID

        result = validate_price_data(self.data)

        self.assertEqual(
            result["goods"][0]["id"],
            MAX_EXTERNAL_ID,
        )

    def test_category_id_overflow(self):
        self.category["id"] = MAX_EXTERNAL_ID + 1

        self.assert_validation_error(
            PriceFieldError,
            "categories[0].id",
        )

    def test_product_id_overflow(self):
        self.product["id"] = MAX_EXTERNAL_ID + 1

        self.assert_validation_error(
            PriceFieldError,
            "goods[0].id",
        )

    def test_category_reference_overflow(self):
        self.product["category"] = MAX_EXTERNAL_ID + 1

        self.assert_validation_error(
            PriceFieldError,
            "goods[0].category",
        )

    def test_negative_quantity(self):
        self.product["quantity"] = -1

        self.assert_validation_error(
            PriceFieldError,
            "goods[0].quantity",
        )

    def test_invalid_quantity_type(self):
        values = (
            True,
            False,
            "15",
            1.5,
            None,
            [],
            {},
            Decimal("10"),
        )

        for value in values:
            with self.subTest(value=value):
                self.product["quantity"] = value

                self.assert_validation_error(
                    PriceFieldError,
                    "goods[0].quantity",
                )

    def test_maximum_quantity(self):
        self.product["quantity"] = MAX_QUANTITY

        result = validate_price_data(self.data)

        self.assertEqual(
            result["goods"][0]["quantity"],
            MAX_QUANTITY,
        )

    def test_quantity_overflow(self):
        self.product["quantity"] = MAX_QUANTITY + 1

        self.assert_validation_error(
            PriceFieldError,
            "goods[0].quantity",
        )


class PriceValidationMoneyTests(PriceValidationBaseTests):
    """Проверки денежных значений."""

    def test_integer_price(self):
        self.product["price"] = 15000

        result = validate_price_data(self.data)

        price = result["goods"][0]["price"]

        self.assertIsInstance(price, Decimal)

        self.assertEqual(
            str(price),
            "15000.00",
        )

    def test_string_price(self):
        self.product["price"] = "15000.59"

        result = validate_price_data(self.data)

        self.assertEqual(
            result["goods"][0]["price"],
            Decimal("15000.59"),
        )

    def test_decimal_price(self):
        self.product["price"] = Decimal("125.40")

        result = validate_price_data(self.data)

        self.assertEqual(
            result["goods"][0]["price"],
            Decimal("125.40"),
        )

    def test_price_with_one_decimal_place(self):
        self.product["price"] = "15000.5"

        result = validate_price_data(self.data)

        self.assertEqual(
            str(result["goods"][0]["price"]),
            "15000.50",
        )

    def test_price_with_spaces(self):
        self.product["price"] = "  15000.50  "

        result = validate_price_data(self.data)

        self.assertEqual(
            result["goods"][0]["price"],
            Decimal("15000.50"),
        )

    def test_minimum_positive_price(self):
        self.product["price"] = "0.01"

        result = validate_price_data(self.data)

        self.assertEqual(
            result["goods"][0]["price"],
            Decimal("0.01"),
        )

    def test_maximum_price(self):
        self.product["price"] = "9999999999.99"

        result = validate_price_data(self.data)

        self.assertEqual(
            result["goods"][0]["price"],
            Decimal("9999999999.99"),
        )

    def test_price_exceeds_maximum(self):
        self.product["price"] = "10000000000.00"

        self.assert_validation_error(
            PriceFieldError,
            "goods[0].price",
        )

    def test_price_integer_part_too_long(self):
        self.product["price"] = 10000000000

        self.assert_validation_error(
            PriceFieldError,
            "goods[0].price",
        )

    def test_price_too_many_decimal_places(self):
        for value in ("10.001", "10.999", "10.000"):
            with self.subTest(value=value):
                self.product["price"] = value

                self.assert_validation_error(
                    PriceFieldError,
                    "goods[0].price",
                )

    def test_zero_price_rejected(self):
        for value in (0, "0", "0.00", Decimal("0.00")):
            with self.subTest(value=value):
                self.product["price"] = value

                self.assert_validation_error(
                    PriceFieldError,
                    "goods[0].price",
                )

    def test_negative_price_rejected(self):
        for value in (-1, "-10.50", Decimal("-1")):
            with self.subTest(value=value):
                self.product["price"] = value

                self.assert_validation_error(
                    PriceFieldError,
                    "goods[0].price",
                )

    def test_invalid_price_type(self):
        values = (
            None,
            True,
            False,
            1.25,
            [],
            {},
        )

        for value in values:
            with self.subTest(value=value):
                self.product["price"] = value

                self.assert_validation_error(
                    PriceFieldError,
                    "goods[0].price",
                )

    def test_invalid_price_format(self):
        values = (
            "",
            "   ",
            "abc",
            "100,50",
            "1 000",
            "1_000",
            "1e3",
            "1E+3",
            "+100",
            ".50",
            "100.",
            "100 рублей",
            "NaN",
            "Infinity",
            "-Infinity",
            ".inf",
            ".nan",
        )

        for value in values:
            with self.subTest(value=value):
                self.product["price"] = value

                self.assert_validation_error(
                    PriceFieldError,
                    "goods[0].price",
                )

    def test_non_finite_decimal_rejected(self):
        values = (
            Decimal("NaN"),
            Decimal("sNaN"),
            Decimal("Infinity"),
            Decimal("-Infinity"),
        )

        for value in values:
            with self.subTest(value=value):
                self.product["price"] = value

                self.assert_validation_error(
                    PriceFieldError,
                    "goods[0].price",
                )

    def test_rrc_is_decimal(self):
        result = validate_price_data(self.data)

        price_rrc = result["goods"][0]["price_rrc"]

        self.assertIsInstance(
            price_rrc,
            Decimal,
        )

        self.assertEqual(
            str(price_rrc),
            "17999.00",
        )

    def test_invalid_rrc(self):
        values = (
            -1,
            0,
            "0.00",
            True,
            False,
            "abc",
            "10.123",
            "10000000000.00",
            "NaN",
            1.5,
        )

        for value in values:
            with self.subTest(value=value):
                self.product["price_rrc"] = value

                self.assert_validation_error(
                    PriceFieldError,
                    "goods[0].price_rrc",
                )

    def test_rrc_can_be_lower_than_price(self):
        self.product["price"] = 10000
        self.product["price_rrc"] = 9000

        result = validate_price_data(self.data)

        self.assertEqual(
            result["goods"][0]["price_rrc"],
            Decimal("9000.00"),
        )

    def test_price_is_not_silently_rounded(self):
        self.product["price"] = "100.999"

        self.assert_validation_error(
            PriceFieldError,
            "goods[0].price",
        )


class PriceValidationParameterTests(PriceValidationBaseTests):
    """Проверки характеристик товаров."""

    def test_string_parameter(self):
        result = validate_price_data(self.data)

        self.assertEqual(
            result["goods"][0]["parameters"]["Цвет"],
            "Чёрный",
        )

    def test_integer_parameter_converted_to_string(self):
        result = validate_price_data(self.data)

        self.assertEqual(
            result["goods"][0]["parameters"]["Память"],
            "128",
        )

    def test_boolean_parameter_converted_to_string(self):
        self.product["parameters"] = {
            "NFC": True,
            "Wi-Fi": False,
        }

        result = validate_price_data(self.data)

        self.assertEqual(
            result["goods"][0]["parameters"],
            {
                "NFC": "true",
                "Wi-Fi": "false",
            },
        )

    def test_parameter_name_is_trimmed(self):
        self.product["parameters"] = {
            "  Цвет  ": "Чёрный",
        }

        result = validate_price_data(self.data)

        self.assertIn(
            "Цвет",
            result["goods"][0]["parameters"],
        )

    def test_parameter_value_is_trimmed(self):
        self.product["parameters"] = {
            "Цвет": "  Белый  ",
        }

        result = validate_price_data(self.data)

        self.assertEqual(
            result["goods"][0]["parameters"]["Цвет"],
            "Белый",
        )

    def test_parameters_must_be_dictionary(self):
        for value in (None, [], 123, True, "text"):
            with self.subTest(value=value):
                self.product["parameters"] = value

                self.assert_validation_error(
                    PriceStructureError,
                    "goods[0].parameters",
                )

    def test_invalid_parameter_name(self):
        for name in ("", "   ", 123, None, True):
            with self.subTest(name=name):
                self.product["parameters"] = {
                    name: "value",
                }

                self.assert_validation_error(
                    PriceFieldError,
                    "goods[0].parameters[0].name",
                )

    def test_parameter_name_length_exceeded(self):
        limit = Parameter._meta.get_field(
            "name"
        ).max_length

        self.product["parameters"] = {
            "А" * (limit + 1): "value",
        }

        self.assert_validation_error(
            PriceFieldError,
            "goods[0].parameters[0].name",
        )

    def test_invalid_parameter_values(self):
        values = (
            None,
            "",
            "   ",
            [],
            {},
            ["value"],
            {"nested": "value"},
            1.5,
        )

        for value in values:
            with self.subTest(value=value):
                self.product["parameters"] = {
                    "Цвет": value,
                }

                self.assert_validation_error(
                    PriceFieldError,
                    "goods[0].parameters.Цвет",
                )

    def test_parameter_value_maximum_length(self):
        self.product["parameters"] = {
            "Описание": "А" * MAX_PARAMETER_VALUE_LENGTH,
        }

        result = validate_price_data(self.data)

        self.assertEqual(
            len(
                result["goods"][0]["parameters"]["Описание"]
            ),
            MAX_PARAMETER_VALUE_LENGTH,
        )

    def test_parameter_value_length_exceeded(self):
        self.product["parameters"] = {
            "Описание": "А" * (
                MAX_PARAMETER_VALUE_LENGTH + 1
            ),
        }

        self.assert_validation_error(
            PriceFieldError,
            "goods[0].parameters.Описание",
        )

    def test_parameter_null_character_rejected(self):
        self.product["parameters"] = {
            "Цвет": "Чёрный\x00Белый",
        }

        self.assert_validation_error(
            PriceFieldError,
            "goods[0].parameters.Цвет",
        )

    def test_duplicate_normalized_parameter_names(self):
        self.product["parameters"] = {
            "Цвет": "Белый",
            "  Цвет  ": "Чёрный",
        }

        self.assert_validation_error(
            PriceDuplicateError,
            "goods[0].parameters.Цвет",
        )

    def test_zero_parameter_value_allowed(self):
        self.product["parameters"] = {
            "Количество": 0,
        }

        result = validate_price_data(self.data)

        self.assertEqual(
            result["goods"][0]["parameters"]["Количество"],
            "0",
        )


class PriceValidationReferenceTests(PriceValidationBaseTests):
    """Проверки связей и уникальности объектов."""

    def test_duplicate_category_id(self):
        self.data["categories"].append(
            {
                "id": 1,
                "name": "Ноутбуки",
            }
        )

        self.assert_validation_error(
            PriceDuplicateError,
            "categories[1].id",
        )

    def test_duplicate_category_name(self):
        self.data["categories"].append(
            {
                "id": 2,
                "name": "Смартфоны",
            }
        )

        self.assert_validation_error(
            PriceDuplicateError,
            "categories[1].name",
        )

    def test_duplicate_normalized_category_name(self):
        self.data["categories"].append(
            {
                "id": 2,
                "name": "  Смартфоны  ",
            }
        )

        self.assert_validation_error(
            PriceDuplicateError,
            "categories[1].name",
        )

    def test_duplicate_product_id(self):
        second_product = deepcopy(self.product)

        second_product["name"] = "Другой товар"

        self.data["goods"].append(second_product)

        self.assert_validation_error(
            PriceDuplicateError,
            "goods[1].id",
        )

    def test_missing_category_reference(self):
        self.product["category"] = 999

        self.assert_validation_error(
            PriceReferenceError,
            "goods[0].category",
        )

    def test_reference_to_second_category(self):
        self.data["categories"].append(
            {
                "id": 2,
                "name": "Ноутбуки",
            }
        )

        self.product["category"] = 2

        result = validate_price_data(self.data)

        self.assertEqual(
            result["goods"][0]["category"],
            2,
        )

    def test_same_product_name_different_ids_allowed(self):
        second_product = deepcopy(self.product)

        second_product["id"] = 1002

        self.data["goods"].append(second_product)

        result = validate_price_data(self.data)

        self.assertEqual(
            len(result["goods"]),
            2,
        )

    def test_category_and_product_may_share_external_id(self):
        self.product["id"] = 1

        result = validate_price_data(self.data)

        self.assertEqual(
            result["goods"][0]["id"],
            result["categories"][0]["id"],
        )

    def test_invalid_data_not_modified_after_error(self):
        self.product["category"] = 999

        original_data = deepcopy(self.data)

        self.assert_validation_error(
            PriceReferenceError,
            "goods[0].category",
        )

        self.assertEqual(
            self.data,
            original_data,
        )


class PriceValidationErrorTests(PriceValidationBaseTests):
    """Проверки интерфейса исключений валидатора."""

    def test_exception_inheritance(self):
        error_classes = (
            PriceStructureError,
            PriceFieldError,
            PriceDuplicateError,
            PriceReferenceError,
        )

        for error_class in error_classes:
            with self.subTest(error_class=error_class):
                self.assertTrue(
                    issubclass(
                        error_class,
                        PriceValidationError,
                    )
                )

    def test_base_error_is_value_error(self):
        self.assertTrue(
            issubclass(
                PriceValidationError,
                ValueError,
            )
        )

    def test_error_dictionary(self):
        self.product["price"] = -1

        error = self.assert_validation_error(
            PriceFieldError,
            "goods[0].price",
        )

        self.assertEqual(
            error.as_dict(),
            {
                "code": "invalid_price_field",
                "path": "goods[0].price",
                "message": "Цена должна быть больше нуля.",
            },
        )

    def test_error_string(self):
        error = PriceFieldError(
            "goods[0].price",
            "Некорректная цена.",
        )

        self.assertEqual(
            str(error),
            "goods[0].price: Некорректная цена.",
        )

    def test_error_codes_are_unique(self):
        error_classes = (
            PriceValidationError,
            PriceStructureError,
            PriceFieldError,
            PriceDuplicateError,
            PriceReferenceError,
        )

        codes = {
            error_class.code
            for error_class in error_classes
        }

        self.assertEqual(
            len(codes),
            len(error_classes),
        )

    def test_second_product_error_path(self):
        second_product = deepcopy(self.product)

        second_product["id"] = 1002
        second_product["quantity"] = -10

        self.data["goods"].append(second_product)

        self.assert_validation_error(
            PriceFieldError,
            "goods[1].quantity",
        )


class PriceValidationYamlIntegrationTests(
    PriceValidationBaseTests
):
    """Проверки совместной работы YAML-парсера и валидатора."""

    def test_parse_and_validate_real_yaml(self):
        content = """
shop: Магазин электроники

categories:
  - id: 1
    name: Смартфоны

goods:
  - id: 1001
    category: 1
    model: Smartphone-X
    name: Смартфон X
    price: 15999.90
    price_rrc: 17999
    quantity: 15
    parameters:
      Цвет: Чёрный
      Память: 128
      NFC: true
""".encode("utf-8")

        parsed = parse_price_yaml(content)

        result = validate_price_data(parsed)

        product = result["goods"][0]

        self.assertEqual(
            product["price"],
            Decimal("15999.90"),
        )

        self.assertEqual(
            product["price_rrc"],
            Decimal("17999.00"),
        )

        self.assertEqual(
            product["quantity"],
            15,
        )

        self.assertEqual(
            product["parameters"]["NFC"],
            "true",
        )

    def test_yaml_decimal_is_parsed_as_string(self):
        content = b"""
shop: Store
categories:
  - id: 1
    name: Phones
goods:
  - id: 1001
    category: 1
    name: Phone
    price: 99.95
    quantity: 10
    parameters: {}
"""

        parsed = parse_price_yaml(content)

        self.assertIsInstance(
            parsed["goods"][0]["price"],
            str,
        )

        result = validate_price_data(parsed)

        self.assertEqual(
            result["goods"][0]["price"],
            Decimal("99.95"),
        )

    def test_yaml_unknown_category(self):
        content = b"""
shop: Store
categories:
  - id: 1
    name: Phones
goods:
  - id: 1001
    category: 999
    name: Phone
    price: 100
    quantity: 10
    parameters: {}
"""

        parsed = parse_price_yaml(content)

        self.assert_validation_error(
            PriceReferenceError,
            "goods[0].category",
            data=parsed,
        )

    def test_yaml_boolean_quantity_rejected(self):
        content = b"""
shop: Store
categories:
  - id: 1
    name: Phones
goods:
  - id: 1001
    category: 1
    name: Phone
    price: 100
    quantity: true
    parameters: {}
"""

        parsed = parse_price_yaml(content)

        self.assert_validation_error(
            PriceFieldError,
            "goods[0].quantity",
            data=parsed,
        )

    def test_yaml_null_rrc_allowed(self):
        content = b"""
shop: Store
categories:
  - id: 1
    name: Phones
goods:
  - id: 1001
    category: 1
    name: Phone
    price: 100
    price_rrc: null
    quantity: 10
    parameters: {}
"""

        parsed = parse_price_yaml(content)

        result = validate_price_data(parsed)

        self.assertIsNone(
            result["goods"][0]["price_rrc"]
        )

    def test_yaml_fractional_quantity_rejected(self):
        content = b"""
shop: Store
categories:
  - id: 1
    name: Phones
goods:
  - id: 1001
    category: 1
    name: Phone
    price: 100
    quantity: 1.5
    parameters: {}
"""

        parsed = parse_price_yaml(content)

        self.assert_validation_error(
            PriceFieldError,
            "goods[0].quantity",
            data=parsed,
        )

    def test_yaml_missing_optional_fields(self):
        content = b"""
shop: Store
categories:
  - id: 1
    name: Phones
goods:
  - id: 1001
    category: 1
    name: Phone
    price: 100
    quantity: 0
    parameters: {}
"""

        parsed = parse_price_yaml(content)

        result = validate_price_data(parsed)

        product = result["goods"][0]

        self.assertEqual(
            product["model"],
            "",
        )

        self.assertIsNone(
            product["price_rrc"]
        )

    def test_yaml_parser_output_not_modified(self):
        content = b"""
shop: Store
categories:
  - id: 1
    name: Phones
goods:
  - id: 1001
    category: 1
    name: Phone
    price: 99.95
    quantity: 10
    parameters:
      NFC: true
"""

        parsed = parse_price_yaml(content)

        original = deepcopy(parsed)

        validate_price_data(parsed)

        self.assertEqual(
            parsed,
            original,
        )