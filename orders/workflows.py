"""Согласованные операции API над заказом и его частями."""

from django.db import transaction

from . import exceptions as errors
from . import services
from .models import Order, OrderStatusHistory, SupplierOrder
from .states import (
    OrderStatus,
    SupplierOrderStatus,
    can_cancel_order,
    can_transition_order_status,
    summarize_supplier_order_statuses,
)


def _locked_order(order_id, *, owner=None):
    """Порядок блокировки для всех операций: заказ, затем части по PK."""
    orders = Order.objects.select_for_update().exclude(status=OrderStatus.BASKET)
    if owner is not None:
        orders = orders.filter(user=owner)
    try:
        order = orders.get(pk=order_id)
    except Order.DoesNotExist as exc:
        raise errors.OrderNotFoundError() from exc
    parts = list(order.supplier_orders.select_for_update().order_by("pk"))
    if not parts:
        raise errors.OrderConsistencyError()
    return order, parts


def _summary(parts):
    return summarize_supplier_order_statuses(part.status for part in parts)


def _set_part(part, target, actor, comment):
    updated = services.change_supplier_order_status(
        supplier_order_id=part.pk,
        new_status=target,
        changed_by=actor,
        comment=comment,
    )
    part.status = updated.status
    return updated


def _sync_order(order, parts, actor, comment):
    """При частичной отмене итог может перескочить сразу несколько этапов."""
    target = _summary(parts).status
    if order.status == target:
        return order
    previous = order.status
    order.status = target
    order.save(update_fields=["status", "updated_at"])
    OrderStatusHistory.objects.create(
        order=order, previous_status=previous, new_status=target,
        changed_by=actor, comment=comment,
    )
    return order


def _cancel(order, parts, actor, comment):
    if not can_cancel_order(order.status) or not _summary(parts).can_cancel_all:
        raise errors.OrderCancellationNotAllowedError()
    for part in parts:
        if part.status != SupplierOrderStatus.CANCELED:
            _set_part(part, SupplierOrderStatus.CANCELED, actor, comment)
    return _sync_order(order, parts, actor, comment)


@transaction.atomic
def cancel_order(*, order_id, actor):
    """Покупатель отменяет только собственный заказ целиком."""
    order, parts = _locked_order(order_id, owner=actor)
    return _cancel(order, parts, actor, "Заказ отменён покупателем.")


@transaction.atomic
def update_order(*, order_id, actor, status, comment=""):
    """Администратор переводит отстающие части на следующий общий этап."""
    if not actor.is_staff:
        raise errors.OrderAccessDeniedError()
    order, parts = _locked_order(order_id)
    if status == OrderStatus.CANCELED:
        return _cancel(order, parts, actor, comment)
    if order.status != _summary(parts).status:
        raise errors.OrderConsistencyError()
    if not can_transition_order_status(order.status, status):
        raise errors.InvalidOrderTransitionError()
    for part in parts:
        if part.status == order.status:
            _set_part(part, status, actor, comment)
    if _summary(parts).status != status:
        raise errors.OrderConsistencyError()
    return services.change_order_status(
        order_id=order.pk, new_status=status, changed_by=actor, comment=comment,
    )


@transaction.atomic
def update_supplier_order(*, part_id, actor, status, comment=""):
    """Доступ ограничен магазином поставщика, итог пересчитывается под блокировкой."""
    own = SupplierOrder.objects.filter(pk=part_id, shop__user=actor)
    order_id = own.values_list("order_id", flat=True).first()
    if order_id is None:
        raise errors.SupplierOrderNotFoundError()
    order, parts = _locked_order(order_id)
    part = next((p for p in parts if p.pk == part_id), None)
    if part is None or not own.filter(order=order).exists():
        raise errors.SupplierOrderNotFoundError()
    if order.status != _summary(parts).status:
        raise errors.OrderConsistencyError()
    updated = _set_part(part, status, actor, comment)
    # Комментарий поставщика остаётся в истории его части.
    _sync_order(order, parts, actor, "Изменён статус выполнения заказа.")
    return updated
