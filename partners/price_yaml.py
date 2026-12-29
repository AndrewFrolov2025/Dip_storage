"""Безопасный разбор YAML-прайс-листов поставщиков."""

import re
from typing import Any

import yaml


MAX_YAML_SIZE_BYTES = 2 * 1024 * 1024
MAX_YAML_DEPTH = 20
MAX_YAML_NODES = 100_000
MAX_YAML_SCALAR_LENGTH = 4_096


class PriceYamlError(Exception):
    """Базовая ошибка обработки YAML-прайс-листа."""


class PriceYamlSizeError(PriceYamlError):
    """Превышен допустимый размер YAML-документа."""


class PriceYamlEncodingError(PriceYamlError):
    """Ошибка кодировки YAML-документа."""


class PriceYamlSyntaxError(PriceYamlError):
    """Ошибка синтаксиса YAML-документа."""


class PriceYamlStructureError(PriceYamlError):
    """Недопустимая структура YAML-документа."""


class PriceYamlLimitError(PriceYamlError):
    """Превышено ограничение сложности YAML-документа."""


class _PriceYamlLoader(yaml.SafeLoader):
    """Ограниченный YAML-загрузчик прайс-листов."""

    # Используем собственные правила определения типов.
    # Стандартные правила SafeLoader не изменяются.
    yaml_implicit_resolvers = {}

    def __init__(self, stream: str) -> None:
        super().__init__(stream)

        self._depth = 0
        self._node_count = 0

    def compose_node(self, parent, index):
        """Проверяет узел до построения дерева документа."""

        event = self.peek_event()

        if isinstance(event, yaml.events.AliasEvent):
            raise PriceYamlStructureError(
                "Использование YAML-ссылок запрещено."
            )

        if getattr(event, "anchor", None) is not None:
            raise PriceYamlStructureError(
                "Использование YAML-якорей запрещено."
            )

        if getattr(event, "tag", None) is not None:
            raise PriceYamlStructureError(
                "Использование явных YAML-тегов запрещено."
            )

        if isinstance(event, yaml.events.ScalarEvent):
            if len(event.value) > MAX_YAML_SCALAR_LENGTH:
                raise PriceYamlLimitError(
                    "Превышена допустимая длина "
                    "скалярного значения YAML."
                )

        if self._depth >= MAX_YAML_DEPTH:
            raise PriceYamlLimitError(
                "Превышена допустимая глубина вложенности YAML."
            )

        self._node_count += 1

        if self._node_count > MAX_YAML_NODES:
            raise PriceYamlLimitError(
                "Превышено допустимое количество узлов YAML."
            )

        self._depth += 1

        try:
            return super().compose_node(parent, index)
        finally:
            self._depth -= 1

    def construct_mapping(
        self,
        node,
        deep: bool = False,
    ) -> dict[str, Any]:
        """Создаёт словарь с контролем ключей."""

        if not isinstance(node, yaml.nodes.MappingNode):
            raise PriceYamlStructureError(
                "Ожидался YAML-словарь."
            )

        mapping: dict[str, Any] = {}

        for key_node, value_node in node.value:
            if not isinstance(key_node, yaml.nodes.ScalarNode):
                raise PriceYamlStructureError(
                    "Ключи YAML-словаря должны быть строками."
                )

            key = self.construct_object(
                key_node,
                deep=deep,
            )

            if not isinstance(key, str):
                raise PriceYamlStructureError(
                    "Ключи YAML-словаря должны быть строками."
                )

            if not key.strip():
                raise PriceYamlStructureError(
                    "Пустые ключи YAML-словаря запрещены."
                )

            if key == "<<":
                raise PriceYamlStructureError(
                    "Объединение YAML-словарей запрещено."
                )

            if key in mapping:
                raise PriceYamlStructureError(
                    "Обнаружен повторяющийся ключ YAML-словаря."
                )

            mapping[key] = self.construct_object(
                value_node,
                deep=deep,
            )

        return mapping


# Разрешаем автоматическое распознавание только
# ограниченного набора простых типов.

_PriceYamlLoader.add_implicit_resolver(
    "tag:yaml.org,2002:null",
    re.compile(r"^(?:null|Null|NULL|~|)\Z"),
    ["n", "N", "~", ""],
)

_PriceYamlLoader.add_implicit_resolver(
    "tag:yaml.org,2002:bool",
    re.compile(r"^(?:true|True|TRUE|false|False|FALSE)\Z"),
    ["t", "T", "f", "F"],
)

_PriceYamlLoader.add_implicit_resolver(
    "tag:yaml.org,2002:int",
    re.compile(r"^[-+]?(?:0|[1-9][0-9]*)\Z"),
    list("-+0123456789"),
)


def parse_price_yaml(content: bytes) -> dict[str, Any]:
    """
    Выполняет безопасный разбор YAML-прайс-листа.

    Принимает исходное содержимое документа в байтах.

    Возвращает непустой Python-словарь.

    Не выполняет проверку бизнес-правил,
    HTTP-запросы и операции с базой данных.

    Raises:
        TypeError:
            Переданы данные неподдерживаемого типа.

        PriceYamlSizeError:
            Превышен допустимый размер документа.

        PriceYamlEncodingError:
            Документ содержит некорректную кодировку.

        PriceYamlSyntaxError:
            Документ содержит некорректный YAML.

        PriceYamlStructureError:
            Обнаружена недопустимая структура документа.

        PriceYamlLimitError:
            Превышены ограничения сложности документа.
    """

    if not isinstance(content, bytes):
        raise TypeError(
            "Содержимое YAML-документа должно иметь тип bytes."
        )

    if len(content) > MAX_YAML_SIZE_BYTES:
        raise PriceYamlSizeError(
            "Размер YAML-документа превышает допустимый предел."
        )

    if not content:
        raise PriceYamlStructureError(
            "YAML-документ не должен быть пустым."
        )

    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise PriceYamlEncodingError(
            "YAML-документ должен использовать кодировку UTF-8."
        ) from exc

    if not text.strip():
        raise PriceYamlStructureError(
            "YAML-документ не должен быть пустым."
        )

    try:
        data = yaml.load(
            text,
            Loader=_PriceYamlLoader,
        )

    except PriceYamlError:
        raise

    except RecursionError as exc:
        raise PriceYamlLimitError(
            "Превышена допустимая сложность YAML-документа."
        ) from exc

    except (yaml.YAMLError, ValueError, OverflowError) as exc:
        raise PriceYamlSyntaxError(
            "Некорректный YAML-документ."
        ) from exc

    if not isinstance(data, dict):
        raise PriceYamlStructureError(
            "Корневой элемент YAML должен быть словарём."
        )

    if not data:
        raise PriceYamlStructureError(
            "Корневой YAML-словарь не должен быть пустым."
        )

    return data