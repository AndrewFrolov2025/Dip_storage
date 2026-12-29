"""Валидация и нормализация прайс-листов поставщиков."""

import re
from decimal import Context, Decimal, InvalidOperation
from typing import Any

from django.core.exceptions import ValidationError
from django.db import models

from products.models import (
    Category,
    Parameter,
    Product,
    ProductInfo,
    ProductParameter,
    Shop,
    ShopCategory,
)

from .price_yaml import MAX_YAML_SCALAR_LENGTH


# Максимальные значения целочисленных типов PostgreSQL.
MAX_EXTERNAL_ID = 2**63 - 1
MAX_QUANTITY = 2**31 - 1

# Дополнительное ограничение для TextField при импорте.
MAX_PARAMETER_VALUE_LENGTH = MAX_YAML_SCALAR_LENGTH


# Допустимый формат денежных значений.
# Запрещены экспоненциальная запись, разделители тысяч,
# отрицательные числа и разделитель дробной части в виде запятой.
_PRICE_PATTERN = re.compile(
    r"[0-9]+(?:\.[0-9]+)?"
)


# Обязательные и необязательные поля прайс-листа.
_ROOT_REQUIRED_FIELDS = (
    "shop",
    "categories",
    "goods",
)

_CATEGORY_REQUIRED_FIELDS = (
    "id",
    "name",
)

_GOODS_REQUIRED_FIELDS = (
    "id",
    "category",
    "name",
    "price",
    "quantity",
    "parameters",
)

_GOODS_OPTIONAL_FIELDS = (
    "model",
    "price_rrc",
)


# Получаем реальные ограничения полей моделей Django.
# Обращения к базе данных здесь не выполняются.
_SHOP_NAME_FIELD = Shop._meta.get_field("name")

_CATEGORY_NAME_FIELD = Category._meta.get_field("name")

_CATEGORY_EXTERNAL_ID_FIELD = (
    ShopCategory._meta.get_field("external_id")
)

_PRODUCT_NAME_FIELD = Product._meta.get_field("name")

_PRODUCT_EXTERNAL_ID_FIELD = (
    ProductInfo._meta.get_field("external_id")
)

_PRODUCT_MODEL_FIELD = ProductInfo._meta.get_field("model")

_PRODUCT_PRICE_FIELD = ProductInfo._meta.get_field("price")

_PRODUCT_PRICE_RRC_FIELD = (
    ProductInfo._meta.get_field("price_rrc")
)

_PRODUCT_QUANTITY_FIELD = (
    ProductInfo._meta.get_field("quantity")
)

_PARAMETER_NAME_FIELD = Parameter._meta.get_field("name")

_PARAMETER_VALUE_FIELD = (
    ProductParameter._meta.get_field("value")
)


class PriceValidationError(ValueError):
    """Базовая ошибка валидации прайс-листа."""

    code = "price_validation_error"

    def __init__(
        self,
        path: str,
        message: str,
    ) -> None:
        self.path = path
        self.message = message

        super().__init__(
            f"{path}: {message}"
        )

    def as_dict(self) -> dict[str, str]:
        """Возвращает сериализуемое представление ошибки."""

        return {
            "code": self.code,
            "path": self.path,
            "message": self.message,
        }


class PriceStructureError(PriceValidationError):
    """Некорректная структура прайс-листа."""

    code = "invalid_price_structure"


class PriceFieldError(PriceValidationError):
    """Некорректное значение поля."""

    code = "invalid_price_field"


class PriceDuplicateError(PriceValidationError):
    """Повторяющееся значение уникального поля."""

    code = "duplicate_price_value"


class PriceReferenceError(PriceValidationError):
    """Некорректная ссылка между объектами прайс-листа."""

    code = "invalid_price_reference"


def _field_path(
    path: str,
    field_name: str,
) -> str:
    """Формирует путь к полю прайс-листа."""

    if path == "$":
        return field_name

    return f"{path}.{field_name}"


def _validate_mapping(
    value: Any,
    path: str,
    *,
    required: tuple[str, ...],
    optional: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Проверяет словарь и набор допустимых полей."""

    if not isinstance(value, dict):
        raise PriceStructureError(
            path,
            "Ожидался словарь.",
        )

    allowed_fields = set(required) | set(optional)

    for key in value:
        if not isinstance(key, str):
            raise PriceStructureError(
                path,
                "Названия полей должны быть строками.",
            )

        if key not in allowed_fields:
            if (
                len(key) > 100
                or not key.isprintable()
            ):
                raise PriceStructureError(
                    path,
                    "Обнаружено неизвестное поле.",
                )

            raise PriceStructureError(
                _field_path(path, key),
                "Неизвестное поле.",
            )

    for field_name in required:
        if field_name not in value:
            raise PriceStructureError(
                _field_path(path, field_name),
                "Обязательное поле отсутствует.",
            )

    return value


def _validate_list(
    value: Any,
    path: str,
) -> list[Any]:
    """Проверяет непустой список."""

    if not isinstance(value, list):
        raise PriceStructureError(
            path,
            "Ожидался список.",
        )

    if not value:
        raise PriceStructureError(
            path,
            "Список не должен быть пустым.",
        )

    return value


def _clean_model_field(
    value: Any,
    path: str,
    field: models.Field,
) -> Any:
    """
    Выполняет стандартную проверку поля Django.

    Используются преобразование типа, проверка ограничений
    поля и его валидаторы.

    Проверки уникальности через базу данных не выполняются.
    """

    try:
        return field.clean(value, None)

    except ValidationError as exc:
        raise PriceFieldError(
            path,
            " ".join(exc.messages),
        ) from exc


def _validate_text(
    value: Any,
    path: str,
    field: models.Field,
    *,
    allow_blank: bool = False,
    max_length: int | None = None,
) -> str:
    """Проверяет и нормализует текстовое значение."""

    if not isinstance(value, str):
        raise PriceFieldError(
            path,
            "Ожидалась строка.",
        )

    if "\x00" in value:
        raise PriceFieldError(
            path,
            "Нулевой символ в строке запрещён.",
        )

    try:
        value.encode("utf-8")

    except UnicodeEncodeError as exc:
        raise PriceFieldError(
            path,
            "Строка содержит некорректные символы Unicode.",
        ) from exc

    normalized = value.strip()

    if not normalized and not allow_blank:
        raise PriceFieldError(
            path,
            "Строка не должна быть пустой.",
        )

    field_max_length = field.max_length

    if (
        field_max_length is not None
        and len(normalized) > field_max_length
    ):
        raise PriceFieldError(
            path,
            (
                "Длина строки не должна превышать "
                f"{field_max_length} символов."
            ),
        )

    if (
        max_length is not None
        and len(normalized) > max_length
    ):
        raise PriceFieldError(
            path,
            (
                "Длина строки не должна превышать "
                f"{max_length} символов."
            ),
        )

    return _clean_model_field(
        normalized,
        path,
        field,
    )


def _validate_integer(
    value: Any,
    path: str,
    field: models.Field,
    *,
    minimum: int,
    maximum: int,
) -> int:
    """Проверяет целое число и допустимый диапазон."""

    if (
        not isinstance(value, int)
        or isinstance(value, bool)
    ):
        raise PriceFieldError(
            path,
            "Ожидалось целое число.",
        )

    if value < minimum:
        raise PriceFieldError(
            path,
            f"Значение не должно быть меньше {minimum}.",
        )

    if value > maximum:
        raise PriceFieldError(
            path,
            f"Значение не должно превышать {maximum}.",
        )

    return _clean_model_field(
        value,
        path,
        field,
    )


def _validate_external_id(
    value: Any,
    path: str,
    field: models.Field,
) -> int:
    """Проверяет внешний идентификатор поставщика."""

    return _validate_integer(
        value,
        path,
        field,
        minimum=1,
        maximum=MAX_EXTERNAL_ID,
    )


def _validate_quantity(
    value: Any,
    path: str,
) -> int:
    """Проверяет количество товара на складе."""

    return _validate_integer(
        value,
        path,
        _PRODUCT_QUANTITY_FIELD,
        minimum=0,
        maximum=MAX_QUANTITY,
    )


def _validate_price(
    value: Any,
    path: str,
    field: models.DecimalField,
    *,
    allow_none: bool = False,
) -> Decimal | None:
    """
    Проверяет денежное значение без использования float.

    Принимает целое число, строку или Decimal.
    Не выполняет округление некорректных значений.
    """

    if value is None:
        if allow_none and field.null:
            return None

        raise PriceFieldError(
            path,
            "Цена должна быть указана.",
        )

    if isinstance(value, bool):
        raise PriceFieldError(
            path,
            "Логическое значение не является ценой.",
        )

    if isinstance(value, str):
        value = value.strip()

        if len(value) > MAX_YAML_SCALAR_LENGTH:
            raise PriceFieldError(
                path,
                "Слишком длинное денежное значение.",
            )

        if not _PRICE_PATTERN.fullmatch(value):
            raise PriceFieldError(
                path,
                "Некорректный формат цены.",
            )

    elif not isinstance(value, (int, Decimal)):
        raise PriceFieldError(
            path,
            "Цена должна быть целым числом или десятичной строкой.",
        )

    try:
        amount = Decimal(value)

    except (InvalidOperation, ValueError, OverflowError) as exc:
        raise PriceFieldError(
            path,
            "Не удалось преобразовать значение цены.",
        ) from exc

    if not amount.is_finite():
        raise PriceFieldError(
            path,
            "Цена должна быть конечным числом.",
        )

    if amount <= 0:
        raise PriceFieldError(
            path,
            "Цена должна быть больше нуля.",
        )

    # Django проверит max_digits, decimal_places,
    # количество цифр целой части и валидаторы модели.
    amount = _clean_model_field(
        amount,
        path,
        field,
    )

    # Масштаб денежного значения получаем из модели.
    # На этом этапе недопустимая точность уже отклонена.
    quantum = Decimal(
        (0, (1,), -field.decimal_places)
    )

    try:
        return amount.quantize(
            quantum,
            context=Context(prec=field.max_digits),
        )

    except InvalidOperation as exc:
        raise PriceFieldError(
            path,
            "Цена выходит за допустимые пределы.",
        ) from exc


def _validate_parameter_value(
    value: Any,
    path: str,
) -> str:
    """Преобразует допустимое значение характеристики в строку."""

    if isinstance(value, bool):
        normalized = "true" if value else "false"

    elif isinstance(value, int):
        try:
            normalized = str(value)

        except ValueError as exc:
            raise PriceFieldError(
                path,
                "Слишком длинное числовое значение.",
            ) from exc

    elif isinstance(value, str):
        normalized = value

    else:
        raise PriceFieldError(
            path,
            (
                "Значение характеристики должно быть строкой, "
                "целым числом или логическим значением."
            ),
        )

    return _validate_text(
        normalized,
        path,
        _PARAMETER_VALUE_FIELD,
        max_length=MAX_PARAMETER_VALUE_LENGTH,
    )


def _validate_parameters(
    value: Any,
    path: str,
) -> dict[str, str]:
    """Проверяет характеристики товарного предложения."""

    if not isinstance(value, dict):
        raise PriceStructureError(
            path,
            "Характеристики должны быть словарём.",
        )

    result: dict[str, str] = {}

    for index, (raw_name, raw_value) in enumerate(
        value.items()
    ):
        name = _validate_text(
            raw_name,
            f"{path}[{index}].name",
            _PARAMETER_NAME_FIELD,
        )

        parameter_path = (
            f"{path}.{name}"
            if name.isprintable()
            else f"{path}[{index}].value"
        )

        if name in result:
            raise PriceDuplicateError(
                parameter_path,
                "Повторяющееся название характеристики.",
            )

        result[name] = _validate_parameter_value(
            raw_value,
            parameter_path,
        )

    return result


def _validate_categories(
    value: Any,
) -> tuple[list[dict[str, Any]], set[int]]:
    """
    Проверяет категории и формирует множество внешних ID.
    """

    categories = _validate_list(
        value,
        "categories",
    )

    result: list[dict[str, Any]] = []

    category_ids: set[int] = set()
    category_names: set[str] = set()

    for index, raw_category in enumerate(categories):
        path = f"categories[{index}]"

        category = _validate_mapping(
            raw_category,
            path,
            required=_CATEGORY_REQUIRED_FIELDS,
        )

        external_id = _validate_external_id(
            category["id"],
            f"{path}.id",
            _CATEGORY_EXTERNAL_ID_FIELD,
        )

        if external_id in category_ids:
            raise PriceDuplicateError(
                f"{path}.id",
                (
                    "Повторяющийся идентификатор "
                    f"категории {external_id}."
                ),
            )

        name = _validate_text(
            category["name"],
            f"{path}.name",
            _CATEGORY_NAME_FIELD,
        )

        if name in category_names:
            raise PriceDuplicateError(
                f"{path}.name",
                "Повторяющееся название категории.",
            )

        category_ids.add(external_id)
        category_names.add(name)

        result.append(
            {
                "id": external_id,
                "name": name,
            }
        )

    return result, category_ids


def _validate_goods(
    value: Any,
    category_ids: set[int],
) -> list[dict[str, Any]]:
    """Проверяет товарные предложения поставщика."""

    goods = _validate_list(
        value,
        "goods",
    )

    result: list[dict[str, Any]] = []

    product_ids: set[int] = set()

    for index, raw_product in enumerate(goods):
        path = f"goods[{index}]"

        product = _validate_mapping(
            raw_product,
            path,
            required=_GOODS_REQUIRED_FIELDS,
            optional=_GOODS_OPTIONAL_FIELDS,
        )

        external_id = _validate_external_id(
            product["id"],
            f"{path}.id",
            _PRODUCT_EXTERNAL_ID_FIELD,
        )

        if external_id in product_ids:
            raise PriceDuplicateError(
                f"{path}.id",
                (
                    "Повторяющийся идентификатор "
                    f"товара {external_id}."
                ),
            )

        category_id = _validate_external_id(
            product["category"],
            f"{path}.category",
            _CATEGORY_EXTERNAL_ID_FIELD,
        )

        if category_id not in category_ids:
            raise PriceReferenceError(
                f"{path}.category",
                (
                    "Категория с идентификатором "
                    f"{category_id} не объявлена."
                ),
            )

        name = _validate_text(
            product["name"],
            f"{path}.name",
            _PRODUCT_NAME_FIELD,
        )

        model = _validate_text(
            product.get("model", ""),
            f"{path}.model",
            _PRODUCT_MODEL_FIELD,
            allow_blank=True,
        )

        price = _validate_price(
            product["price"],
            f"{path}.price",
            _PRODUCT_PRICE_FIELD,
        )

        price_rrc = _validate_price(
            product.get("price_rrc"),
            f"{path}.price_rrc",
            _PRODUCT_PRICE_RRC_FIELD,
            allow_none=True,
        )

        quantity = _validate_quantity(
            product["quantity"],
            f"{path}.quantity",
        )

        parameters = _validate_parameters(
            product["parameters"],
            f"{path}.parameters",
        )

        product_ids.add(external_id)

        result.append(
            {
                "id": external_id,
                "category": category_id,
                "model": model,
                "name": name,
                "price": price,
                "price_rrc": price_rrc,
                "quantity": quantity,
                "parameters": parameters,
            }
        )

    return result


def validate_price_data(
    data: dict[str, Any],
) -> dict[str, Any]:
    """
    Проверяет и нормализует прайс-лист поставщика.

    Принимает результат работы parse_price_yaml().

    Возвращает новый словарь с нормализованными данными.

    Денежные значения преобразуются в Decimal.
    Значения характеристик преобразуются в строки.
    Внешние идентификаторы сохраняются целыми числами.

    Не изменяет исходные данные.
    Не выполняет запросы к базе данных.
    Не создаёт и не обновляет объекты Django.

    Требует инициализированного окружения Django
    для получения метаданных моделей.

    Raises:
        PriceStructureError:
            Нарушена структура прайс-листа.

        PriceFieldError:
            Обнаружено некорректное значение поля.

        PriceDuplicateError:
            Обнаружен дубликат уникального значения.

        PriceReferenceError:
            Товар ссылается на отсутствующую категорию.
    """

    root = _validate_mapping(
        data,
        "$",
        required=_ROOT_REQUIRED_FIELDS,
    )

    shop_name = _validate_text(
        root["shop"],
        "shop",
        _SHOP_NAME_FIELD,
    )

    categories, category_ids = _validate_categories(
        root["categories"],
    )

    goods = _validate_goods(
        root["goods"],
        category_ids,
    )

    return {
        "shop": shop_name,
        "categories": categories,
        "goods": goods,
    }