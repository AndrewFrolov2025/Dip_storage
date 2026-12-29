"""Тесты входного контракта импорта. Доступ к БД не требуется."""

from decimal import Decimal
from hashlib import sha256
from io import BytesIO, StringIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase

from .price_input import prepare_price, prepare_price_file
from .price_validation import PriceReferenceError, PriceStructureError
from .price_yaml import (
    MAX_YAML_SIZE_BYTES,
    PriceYamlEncodingError,
    PriceYamlSizeError,
    PriceYamlStructureError,
    PriceYamlSyntaxError,
)


VALID = """shop: Магазин
categories:
  - id: 1
    name: Кабели
goods:
  - id: 42
    category: 1
    name: Кабель USB
    price: 125.50
    quantity: 0
    parameters:
      Длина: 2
""".encode("utf-8")


class ShortReader(BytesIO):
    def read(self, size=-1):
        return super().read(min(7, size))


class PriceInputTests(SimpleTestCase):
    def test_normalization(self):
        result = prepare_price(VALID)
        self.assertEqual(result.data["shop"], "Магазин")
        item = result.data["goods"][0]
        self.assertEqual(item["price"], Decimal("125.50"))
        self.assertIsInstance(item["price"], Decimal)
        self.assertEqual(item["parameters"], {"Длина": "2"})
        self.assertEqual(item["quantity"], 0)
        self.assertEqual(item["model"], "")
        self.assertIsNone(item["price_rrc"])

    def test_original_bytes(self):
        result = prepare_price(VALID)
        self.assertEqual(result.content, VALID)
        self.assertEqual(result.size_bytes, len(VALID))
        self.assertEqual(result.checksum, sha256(VALID).hexdigest())

    def test_bom_changes_hash_not_data(self):
        first = prepare_price(VALID)
        second = prepare_price(bytes.fromhex("efbbbf") + VALID)
        self.assertEqual(first.data, second.data)
        self.assertNotEqual(first.checksum, second.checksum)

    def test_uploaded_file(self):
        with SimpleUploadedFile("price.yaml", VALID) as upload:
            self.assertEqual(prepare_price_file(upload), prepare_price(VALID))
            self.assertFalse(upload.closed)

    def test_short_reads_from_current_position(self):
        with ShortReader(b"skip" + VALID) as stream:
            stream.seek(4)
            self.assertEqual(prepare_price_file(stream), prepare_price(VALID))

    def test_exact_limit(self):
        content = VALID.ljust(MAX_YAML_SIZE_BYTES, b" ")
        result = prepare_price_file(BytesIO(content))
        self.assertEqual(result.size_bytes, MAX_YAML_SIZE_BYTES)

    def test_oversize_stops_after_first_extra_byte(self):
        stream = BytesIO(b"x" * (MAX_YAML_SIZE_BYTES + 100))
        with self.assertRaises(PriceYamlSizeError):
            prepare_price_file(stream)
        self.assertEqual(stream.tell(), MAX_YAML_SIZE_BYTES + 1)

    def test_text_stream_rejected(self):
        with self.assertRaises(TypeError):
            prepare_price_file(StringIO(VALID.decode()))

    def test_empty_file(self):
        with self.assertRaises(PriceYamlStructureError):
            prepare_price_file(BytesIO())

    def test_invalid_encoding(self):
        with self.assertRaises(PriceYamlEncodingError):
            prepare_price(bytes([255]))

    def test_invalid_syntax(self):
        with self.assertRaises(PriceYamlSyntaxError):
            prepare_price(b"shop: [")

    def test_unknown_category(self):
        with self.assertRaises(PriceReferenceError):
            prepare_price(VALID.replace(b"category: 1", b"category: 5"))

    def test_empty_goods_rejected(self):
        with self.assertRaises(PriceStructureError):
            prepare_price(VALID.split(b"goods:")[0] + b"goods: []")
