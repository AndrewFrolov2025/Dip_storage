"""
Статусы заказов и правила переходов между ними.

Модуль определяет жизненный цикл покупательских заказов
и заказов поставщиков независимо от представлений,
сериализаторов и административной панели.
"""

from collections.abc import Iterable
from types import MappingProxyType
from typing import NamedTuple

from django.db import models
from django.utils.translation import gettext_lazy as _


class OrderStatus(models.TextChoices):
    """Допустимые статусы заказа покупателя."""

    BASKET = "basket", _("Корзина")
    NEW = "new", _("Новый")
    CONFIRMED = "confirmed", _("Подтверждён")
    ASSEMBLED = "assembled", _("Собран")
    SENT = "sent", _("Отправлен")
    DELIVERED = "delivered", _("Доставлен")
    CANCELED = "canceled", _("Отменён")


class SupplierOrderStatus(models.TextChoices):
    """Допустимые статусы заказа поставщика."""

    NEW = "new", _("Новый")
    CONFIRMED = "confirmed", _("Подтверждён")
    ASSEMBLED = "assembled", _("Собран")
    SENT = "sent", _("Отправлен")
    DELIVERED = "delivered", _("Доставлен")
    CANCELED = "canceled", _("Отменён")


# ---------------------------------------------------------
# Статусы заказа покупателя.
# ---------------------------------------------------------

ALLOWED_ORDER_TRANSITIONS = MappingProxyType(
    {
        OrderStatus.BASKET: frozenset(
            {
                OrderStatus.NEW,
            }
        ),
        OrderStatus.NEW: frozenset(
            {
                OrderStatus.CONFIRMED,
                OrderStatus.CANCELED,
            }
        ),
        OrderStatus.CONFIRMED: frozenset(
            {
                OrderStatus.ASSEMBLED,
                OrderStatus.CANCELED,
            }
        ),
        OrderStatus.ASSEMBLED: frozenset(
            {
                OrderStatus.SENT,
                OrderStatus.CANCELED,
            }
        ),
        OrderStatus.SENT: frozenset(
            {
                OrderStatus.DELIVERED,
            }
        ),
        OrderStatus.DELIVERED: frozenset(),
        OrderStatus.CANCELED: frozenset(),
    }
)


FINAL_ORDER_STATUSES = frozenset(
    status
    for status, transitions in ALLOWED_ORDER_TRANSITIONS.items()
    if not transitions
)


CANCELABLE_ORDER_STATUSES = frozenset(
    status
    for status, transitions in ALLOWED_ORDER_TRANSITIONS.items()
    if OrderStatus.CANCELED in transitions
)


def get_allowed_order_transitions(
    current_status: str,
) -> frozenset[OrderStatus]:
    """
    Возвращает допустимые следующие статусы заказа.

    Для неизвестного статуса возвращается пустой набор.
    """

    return ALLOWED_ORDER_TRANSITIONS.get(
        current_status,
        frozenset(),
    )


def can_transition_order_status(
    current_status: str,
    new_status: str,
) -> bool:
    """Проверяет допустимость прямого перехода статуса."""

    return new_status in get_allowed_order_transitions(
        current_status,
    )


def is_final_order_status(status: str) -> bool:
    """Проверяет, является ли статус заказа конечным."""

    return status in FINAL_ORDER_STATUSES


def can_cancel_order(status: str) -> bool:
    """
    Проверяет возможность отмены по общему статусу.

    Для заказа с несколькими поставщиками требуется
    дополнительная проверка статусов всех его частей.
    """

    return status in CANCELABLE_ORDER_STATUSES


# ---------------------------------------------------------
# Статусы заказа поставщика.
# ---------------------------------------------------------

ALLOWED_SUPPLIER_ORDER_TRANSITIONS = MappingProxyType(
    {
        SupplierOrderStatus.NEW: frozenset(
            {
                SupplierOrderStatus.CONFIRMED,
                SupplierOrderStatus.CANCELED,
            }
        ),
        SupplierOrderStatus.CONFIRMED: frozenset(
            {
                SupplierOrderStatus.ASSEMBLED,
                SupplierOrderStatus.CANCELED,
            }
        ),
        SupplierOrderStatus.ASSEMBLED: frozenset(
            {
                SupplierOrderStatus.SENT,
                SupplierOrderStatus.CANCELED,
            }
        ),
        SupplierOrderStatus.SENT: frozenset(
            {
                SupplierOrderStatus.DELIVERED,
            }
        ),
        SupplierOrderStatus.DELIVERED: frozenset(),
        SupplierOrderStatus.CANCELED: frozenset(),
    }
)


FINAL_SUPPLIER_ORDER_STATUSES = frozenset(
    status
    for status, transitions
    in ALLOWED_SUPPLIER_ORDER_TRANSITIONS.items()
    if not transitions
)


CANCELABLE_SUPPLIER_ORDER_STATUSES = frozenset(
    status
    for status, transitions
    in ALLOWED_SUPPLIER_ORDER_TRANSITIONS.items()
    if SupplierOrderStatus.CANCELED in transitions
)


def get_allowed_supplier_order_transitions(
    current_status: str,
) -> frozenset[SupplierOrderStatus]:
    """
    Возвращает допустимые следующие статусы
    заказа поставщика.
    """

    return ALLOWED_SUPPLIER_ORDER_TRANSITIONS.get(
        current_status,
        frozenset(),
    )


def can_transition_supplier_order_status(
    current_status: str,
    new_status: str,
) -> bool:
    """
    Проверяет допустимость перехода между
    статусами заказа поставщика.
    """

    return new_status in get_allowed_supplier_order_transitions(
        current_status,
    )


def is_final_supplier_order_status(
    status: str,
) -> bool:
    """
    Проверяет, является ли статус заказа
    поставщика конечным.
    """

    return status in FINAL_SUPPLIER_ORDER_STATUSES


def can_cancel_supplier_order(
    status: str,
) -> bool:
    """
    Проверяет возможность отмены заказа поставщика.
    """

    return status in CANCELABLE_SUPPLIER_ORDER_STATUSES


# ---------------------------------------------------------
# Определение общего состояния заказа покупателя.
# ---------------------------------------------------------

SUPPLIER_ORDER_PROGRESS = (
    SupplierOrderStatus.NEW,
    SupplierOrderStatus.CONFIRMED,
    SupplierOrderStatus.ASSEMBLED,
    SupplierOrderStatus.SENT,
    SupplierOrderStatus.DELIVERED,
)


class OrderStatusSummary(NamedTuple):
    """Результат расчёта общего состояния заказа."""

    status: OrderStatus
    is_partially_canceled: bool
    can_cancel_all: bool


def summarize_supplier_order_statuses(
    statuses: Iterable[str],
) -> OrderStatusSummary:
    """
    Рассчитывает общее состояние заказа покупателя.

    Отменённые части исключаются из расчёта
    прогресса исполнения.

    Если отменены все части, общий заказ
    считается отменённым.

    Функция не выполняет запросы к базе данных.
    """

    normalized_statuses = tuple(
        SupplierOrderStatus(status)
        for status in statuses
    )

    if not normalized_statuses:
        raise ValueError(
            "Невозможно определить статус заказа "
            "без заказов поставщиков."
        )

    active_statuses = tuple(
        status
        for status in normalized_statuses
        if status != SupplierOrderStatus.CANCELED
    )

    if not active_statuses:
        return OrderStatusSummary(
            status=OrderStatus.CANCELED,
            is_partially_canceled=False,
            can_cancel_all=False,
        )

    current_status = min(
        active_statuses,
        key=SUPPLIER_ORDER_PROGRESS.index,
    )

    is_partially_canceled = (
        len(active_statuses) < len(normalized_statuses)
    )

    can_cancel_all = all(
        can_cancel_supplier_order(status)
        for status in active_statuses
    )

    return OrderStatusSummary(
        status=OrderStatus(current_status.value),
        is_partially_canceled=is_partially_canceled,
        can_cancel_all=can_cancel_all,
    )