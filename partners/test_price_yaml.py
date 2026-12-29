"""Модульные тесты YAML-парсера прайс-листов."""

import unittest
from unittest.mock import patch

import yaml

from partners.price_yaml import (
    MAX_YAML_SCALAR_LENGTH,
    MAX_YAML_SIZE_BYTES,
    PriceYamlEncodingError,
    PriceYamlError,
    PriceYamlLimitError,
    PriceYamlSizeError,
    PriceYamlStructureError,
    PriceYamlSyntaxError,
    parse_price_yaml,
)


VALID_PRICE_YAML = """
shop: Тестовый поставщик

categories:
  - id: 1
    name: Смартфоны

  - id: 2
    name: Аксессуары

goods:
  - id: 1001
    category: 1
    model: smartphone
    name: Тестовый смартфон
    price: 15000
    price_rrc: 18000
    quantity: 10
    parameters:
      Цвет: Чёрный
      Память: 128 ГБ

  - id: 1002
    category: 2
    model: case
    name: Защитный чехол
    price: 500
    price_rrc: 800
    quantity: 25
    parameters:
      Цвет: Красный
      Материал: Силикон
""".encode("utf-8")


class PriceYamlParserValidTests(unittest.TestCase):
    """Проверка корректных YAML-документов."""

    def setUp(self):
        self.data = parse_price_yaml(VALID_PRICE_YAML)

    def test_returns_dictionary(self):
        self.assertIsInstance(self.data, dict)

    def test_shop_name(self):
        self.assertEqual(
            self.data["shop"],
            "Тестовый поставщик",
        )

    def test_categories_count(self):
        self.assertEqual(
            len(self.data["categories"]),
            2,
        )

    def test_category_data(self):
        self.assertEqual(
            self.data["categories"][0],
            {
                "id": 1,
                "name": "Смартфоны",
            },
        )

    def test_goods_count(self):
        self.assertEqual(
            len(self.data["goods"]),
            2,
        )

    def test_product_identifiers(self):
        product = self.data["goods"][0]

        self.assertEqual(product["id"], 1001)
        self.assertEqual(product["category"], 1)

    def test_product_name_and_model(self):
        product = self.data["goods"][0]

        self.assertEqual(
            product["name"],
            "Тестовый смартфон",
        )

        self.assertEqual(
            product["model"],
            "smartphone",
        )

    def test_product_prices(self):
        product = self.data["goods"][0]

        self.assertEqual(product["price"], 15000)
        self.assertEqual(product["price_rrc"], 18000)

        self.assertIs(type(product["price"]), int)
        self.assertIs(type(product["price_rrc"]), int)

    def test_product_quantity(self):
        product = self.data["goods"][0]

        self.assertEqual(product["quantity"], 10)
        self.assertIs(type(product["quantity"]), int)

    def test_product_parameters(self):
        parameters = self.data["goods"][0]["parameters"]

        self.assertEqual(parameters["Цвет"], "Чёрный")
        self.assertEqual(parameters["Память"], "128 ГБ")

    def test_second_product(self):
        product = self.data["goods"][1]

        self.assertEqual(product["id"], 1002)
        self.assertEqual(product["price"], 500)
        self.assertEqual(product["quantity"], 25)

    def test_utf8_bom_supported(self):
        content = b"\xef\xbb\xbf" + VALID_PRICE_YAML

        result = parse_price_yaml(content)

        self.assertEqual(result, self.data)

    def test_windows_line_endings(self):
        content = VALID_PRICE_YAML.replace(
            b"\n",
            b"\r\n",
        )

        result = parse_price_yaml(content)

        self.assertEqual(result, self.data)

    def test_yaml_comments_supported(self):
        content = b"# Price list\nshop: Example # Shop name\n"

        result = parse_price_yaml(content)

        self.assertEqual(
            result,
            {"shop": "Example"},
        )

    def test_explicit_document_markers_supported(self):
        content = b"---\nshop: Example\n...\n"

        result = parse_price_yaml(content)

        self.assertEqual(
            result,
            {"shop": "Example"},
        )

    def test_inline_collections_supported(self):
        content = b"shop: Example\ngoods: [{id: 1, price: 500}]\n"

        result = parse_price_yaml(content)

        self.assertEqual(
            result["goods"],
            [{"id": 1, "price": 500}],
        )

    def test_business_validation_is_not_performed(self):
        content = b"shop: Example\n"

        result = parse_price_yaml(content)

        self.assertEqual(
            result,
            {"shop": "Example"},
        )


class PriceYamlParserScalarTests(unittest.TestCase):
    """Проверка правил преобразования простых типов."""

    def test_integer_values(self):
        content = b"positive: 100\nnegative: -5\nzero: 0\n"

        result = parse_price_yaml(content)

        self.assertEqual(result["positive"], 100)
        self.assertEqual(result["negative"], -5)
        self.assertEqual(result["zero"], 0)

    def test_boolean_values(self):
        content = b"enabled: true\ndisabled: false\n"

        result = parse_price_yaml(content)

        self.assertIs(result["enabled"], True)
        self.assertIs(result["disabled"], False)

    def test_null_values(self):
        content = b"first: null\nsecond: ~\nthird:\n"

        result = parse_price_yaml(content)

        self.assertIsNone(result["first"])
        self.assertIsNone(result["second"])
        self.assertIsNone(result["third"])

    def test_yes_no_on_off_remain_strings(self):
        content = (
            b"first: Yes\n"
            b"second: No\n"
            b"third: ON\n"
            b"fourth: OFF\n"
        )

        result = parse_price_yaml(content)

        self.assertEqual(result["first"], "Yes")
        self.assertEqual(result["second"], "No")
        self.assertEqual(result["third"], "ON")
        self.assertEqual(result["fourth"], "OFF")

    def test_leading_zero_identifier_remains_string(self):
        result = parse_price_yaml(b"code: 00123\n")

        self.assertEqual(result["code"], "00123")

    def test_date_remains_string(self):
        result = parse_price_yaml(b"date: 2026-12-28\n")

        self.assertEqual(
            result["date"],
            "2026-12-28",
        )

    def test_decimal_price_remains_string(self):
        result = parse_price_yaml(b"price: 1500.50\n")

        self.assertEqual(
            result["price"],
            "1500.50",
        )

    def test_quoted_integer_remains_string(self):
        result = parse_price_yaml(b'code: "12345"\n')

        self.assertEqual(
            result["code"],
            "12345",
        )

    def test_standard_safe_loader_is_not_modified(self):
        result = yaml.safe_load("value: ON")

        self.assertIs(result["value"], True)


class PriceYamlParserInvalidTests(unittest.TestCase):
    """Проверка некорректных YAML-документов."""

    def test_empty_bytes_rejected(self):
        with self.assertRaises(PriceYamlStructureError):
            parse_price_yaml(b"")

    def test_whitespace_only_rejected(self):
        with self.assertRaises(PriceYamlStructureError):
            parse_price_yaml(b"   \n\t  \n")

    def test_bom_only_rejected(self):
        with self.assertRaises(PriceYamlStructureError):
            parse_price_yaml(b"\xef\xbb\xbf")

    def test_comments_only_rejected(self):
        with self.assertRaises(PriceYamlStructureError):
            parse_price_yaml(b"# Empty price list\n")

    def test_invalid_utf8_rejected(self):
        with self.assertRaises(PriceYamlEncodingError):
            parse_price_yaml(b"shop: \xff\xfe\xfa")

    def test_invalid_yaml_syntax_rejected(self):
        content = b"shop: Example\ngoods: [1, 2,\n"

        with self.assertRaises(PriceYamlSyntaxError):
            parse_price_yaml(content)

    def test_empty_dictionary_rejected(self):
        with self.assertRaises(PriceYamlStructureError):
            parse_price_yaml(b"{}")

    def test_root_list_rejected(self):
        with self.assertRaises(PriceYamlStructureError):
            parse_price_yaml(b"- first\n- second\n")

    def test_root_string_rejected(self):
        with self.assertRaises(PriceYamlStructureError):
            parse_price_yaml(b"Example")

    def test_root_integer_rejected(self):
        with self.assertRaises(PriceYamlStructureError):
            parse_price_yaml(b"12345")

    def test_root_null_rejected(self):
        with self.assertRaises(PriceYamlStructureError):
            parse_price_yaml(b"null")

    def test_multiple_documents_rejected(self):
        content = (
            b"---\n"
            b"shop: First\n"
            b"---\n"
            b"shop: Second\n"
        )

        with self.assertRaises(PriceYamlSyntaxError):
            parse_price_yaml(content)

    def test_duplicate_root_keys_rejected(self):
        content = b"shop: First\nshop: Second\n"

        with self.assertRaises(PriceYamlStructureError):
            parse_price_yaml(content)

    def test_duplicate_nested_keys_rejected(self):
        content = (
            b"goods:\n"
            b"  - id: 1\n"
            b"    price: 1500\n"
            b"    price: 2000\n"
        )

        with self.assertRaises(PriceYamlStructureError):
            parse_price_yaml(content)

    def test_duplicate_parameter_keys_rejected(self):
        content = (
            b"parameters:\n"
            b"  Color: Black\n"
            b"  Color: White\n"
        )

        with self.assertRaises(PriceYamlStructureError):
            parse_price_yaml(content)

    def test_numeric_dictionary_key_rejected(self):
        with self.assertRaises(PriceYamlStructureError):
            parse_price_yaml(b"123: Example\n")

    def test_boolean_dictionary_key_rejected(self):
        with self.assertRaises(PriceYamlStructureError):
            parse_price_yaml(b"true: Example\n")

    def test_empty_dictionary_key_rejected(self):
        with self.assertRaises(PriceYamlStructureError):
            parse_price_yaml(b'"": Example\n')

    def test_complex_dictionary_key_rejected(self):
        content = b"? [first, second]\n: Example\n"

        with self.assertRaises(PriceYamlStructureError):
            parse_price_yaml(content)

    def test_unsupported_input_types_rejected(self):
        invalid_values = (
            None,
            "shop: Example",
            123,
            [],
            {},
            bytearray(b"shop: Example"),
        )

        for value in invalid_values:
            with self.subTest(value_type=type(value).__name__):
                with self.assertRaises(TypeError):
                    parse_price_yaml(value)


class PriceYamlParserSecurityTests(unittest.TestCase):
    """Проверка защитных ограничений YAML-парсера."""

    def test_yaml_anchor_rejected(self):
        content = b"shop: &shop_name Example\n"

        with self.assertRaises(PriceYamlStructureError):
            parse_price_yaml(content)

    def test_yaml_alias_rejected(self):
        content = b"shop: *unknown_reference\n"

        with self.assertRaises(PriceYamlStructureError):
            parse_price_yaml(content)

    def test_yaml_merge_key_rejected(self):
        content = b"goods:\n  <<: {price: 100}\n"

        with self.assertRaises(PriceYamlStructureError):
            parse_price_yaml(content)

    def test_python_specific_tag_rejected(self):
        content = b"value: !!python/tuple [1, 2, 3]\n"

        with self.assertRaises(PriceYamlStructureError):
            parse_price_yaml(content)

    def test_explicit_yaml_tag_rejected(self):
        content = b"value: !!str 123\n"

        with self.assertRaises(PriceYamlStructureError):
            parse_price_yaml(content)

    def test_custom_yaml_tag_rejected(self):
        content = b"value: !custom Example\n"

        with self.assertRaises(PriceYamlStructureError):
            parse_price_yaml(content)

    def test_oversized_document_rejected(self):
        content = b"A" * (MAX_YAML_SIZE_BYTES + 1)

        with self.assertRaises(PriceYamlSizeError):
            parse_price_yaml(content)

    def test_document_at_size_limit_accepted(self):
        prefix = b"shop: Example\n#"

        content = prefix + b"A" * (
            MAX_YAML_SIZE_BYTES - len(prefix)
        )

        result = parse_price_yaml(content)

        self.assertEqual(
            result,
            {"shop": "Example"},
        )

    @patch("partners.price_yaml.MAX_YAML_DEPTH", 3)
    def test_excessive_depth_rejected(self):
        content = b"a:\n  b:\n    c: 1\n"

        with self.assertRaises(PriceYamlLimitError):
            parse_price_yaml(content)

    @patch("partners.price_yaml.MAX_YAML_DEPTH", 3)
    def test_depth_at_limit_accepted(self):
        content = b"a:\n  b: 1\n"

        result = parse_price_yaml(content)

        self.assertEqual(
            result,
            {"a": {"b": 1}},
        )

    @patch("partners.price_yaml.MAX_YAML_NODES", 3)
    def test_excessive_node_count_rejected(self):
        content = b"a: 1\nb: 2\n"

        with self.assertRaises(PriceYamlLimitError):
            parse_price_yaml(content)

    @patch("partners.price_yaml.MAX_YAML_NODES", 3)
    def test_node_count_at_limit_accepted(self):
        content = b"a: 1\n"

        result = parse_price_yaml(content)

        self.assertEqual(
            result,
            {"a": 1},
        )

    def test_excessive_scalar_length_rejected(self):
        content = b"value: " + b"A" * (
            MAX_YAML_SCALAR_LENGTH + 1
        )

        with self.assertRaises(PriceYamlLimitError):
            parse_price_yaml(content)

    def test_scalar_length_at_limit_accepted(self):
        content = b"value: " + b"A" * MAX_YAML_SCALAR_LENGTH

        result = parse_price_yaml(content)

        self.assertEqual(
            len(result["value"]),
            MAX_YAML_SCALAR_LENGTH,
        )

    def test_base_exception_catches_parser_errors(self):
        invalid_documents = (
            b"",
            b"\xff\xfe",
            b"goods: [",
            b"shop: First\nshop: Second\n",
        )

        for content in invalid_documents:
            with self.subTest(content=content):
                with self.assertRaises(PriceYamlError):
                    parse_price_yaml(content)

    def test_parser_recovers_after_failed_parsing(self):
        with self.assertRaises(PriceYamlStructureError):
            parse_price_yaml(b"shop: First\nshop: Second\n")

        result = parse_price_yaml(b"shop: Example\n")

        self.assertEqual(
            result,
            {"shop": "Example"},
        )

    def test_separate_calls_return_independent_objects(self):
        first = parse_price_yaml(VALID_PRICE_YAML)
        second = parse_price_yaml(VALID_PRICE_YAML)

        first["goods"][0]["price"] = 1

        self.assertEqual(
            second["goods"][0]["price"],
            15000,
        )


if __name__ == "__main__":
    unittest.main()