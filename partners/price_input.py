"""Единая подготовка YAML-прайса из файла или уже полученных байтов."""

from dataclasses import dataclass, field
from hashlib import sha256
from typing import Any, BinaryIO

from .price_validation import validate_price_data
from .price_yaml import MAX_YAML_SIZE_BYTES, PriceYamlSizeError, parse_price_yaml


@dataclass(frozen=True, slots=True)
class PreparedPrice:
    """Снимок источника и результат проверки. Хеш относится к исходным байтам."""

    content: bytes = field(repr=False)
    checksum: str
    data: dict[str, Any] = field(repr=False)

    @property
    def size_bytes(self) -> int:
        return len(self.content)


def prepare_price(content: bytes) -> PreparedPrice:
    """Проверить YAML без записи в БД. Ошибки парсера и валидатора не заменяются."""
    data = validate_price_data(parse_price_yaml(content))
    return PreparedPrice(
        content=content,
        checksum=sha256(content).hexdigest(),
        data=data,
    )


def prepare_price_file(stream: BinaryIO) -> PreparedPrice:
    """Читать с текущей позиции до EOF, не закрывая поток вызывающего кода."""
    buffer = bytearray()
    while True:
        remaining = MAX_YAML_SIZE_BYTES - len(buffer)
        chunk = stream.read(min(64 * 1024, remaining + 1))
        if not isinstance(chunk, bytes):
            raise TypeError("Ожидался двоичный поток прайс-листа.")
        if not chunk:
            return prepare_price(bytes(buffer))
        if len(chunk) > remaining:
            raise PriceYamlSizeError(
                "Размер YAML-документа превышает допустимый предел."
            )
        buffer.extend(chunk)
