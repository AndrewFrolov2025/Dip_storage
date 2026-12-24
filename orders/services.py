from collections import defaultdict
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from products.models import ProductInfo

from .exceptions import (
    EmptyBasketError,
    InsufficientStockError,
    InvalidDeliveryContactError,
    InvalidOrderStatusError,
    InvalidOrderTransitionError,
    OrderAlreadyProcessedError,
    OrderCancellationNotAllowedError,
    OrderConsistencyError,
    OrderNotFoundError,
    OrderPriceChangedError,
    ProductUnavailableError,
    ShopUnavailableError,
)
from .models import (
    Order,
    OrderItem,
    OrderStatusHistory,
    SupplierOrder,
    SupplierOrderStatusHistory,
)
from .states import (
    OrderStatus,
    SupplierOrderStatus,
    can_cancel_supplier_order,
    can_transition_order_status,
)


DELIVERY_SNAPSHOT_FIELDS = (
    "last_name",
    "first_name",
    "middle_name",
    "email",
    "phone",
    "city",
    "street",
    "house",
    "structure",
    "building",
    "apartment",
)


def _delivery_snapshot(contact) -> dict[str, str]:
    return {
        field: getattr(contact, field, "")
        for field in DELIVERY_SNAPSHOT_FIELDS
    }


def _load_locked_order(order) -> Order:
    order_id = getattr(order, "pk", order)

    try:
        return (
            Order.objects
            .select_for_update()
            .get(pk=order_id)
        )
    except Order.DoesNotExist as exc:
        raise OrderNotFoundError from exc


def _validate_basket_contact(order: Order):
    if order.contact_id is None:
        raise InvalidDeliveryContactError(
            "ля оформления заказа необходимо выбрать "
            "контакт доставки."
        )

    if order.contact.user_id != order.user_id:
        raise InvalidDeliveryContactError


def _load_locked_product_infos(items):
    product_info_ids = {
        item.product_info_id
        for item in items
    }

    return {
        product_info.pk: product_info
        for product_info in (
            ProductInfo.objects
            .select_for_update()
            .select_related("shop", "product")
            .filter(pk__in=product_info_ids)
        )
    }


def _validate_basket_items(items, product_infos):
    for item in items:
        product_info = product_infos.get(item.product_info_id)

        if product_info is None:
            raise ProductUnavailableError(
                "Товарное предложение больше не существует."
            )

        if not product_info.is_active:
            raise ProductUnavailableError(
                f"Товар «{product_info.product.name}» "
                "недоступен для заказа."
            )

        if not product_info.shop.state:
            raise ShopUnavailableError(
                f"агазин «{product_info.shop.name}» "
                "временно не принимает заказы."
            )

        if item.unit_price != product_info.price:
            raise OrderPriceChangedError

        if item.quantity > product_info.quantity:
            raise InsufficientStockError(
                f"едостаточно товара "
                f"«{product_info.product.name}» на складе."
            )


def _create_supplier_orders(order: Order, items):
    grouped_items = defaultdict(list)

    for item in items:
        grouped_items[item.product_info.shop_id].append(item)

    supplier_orders = []

    for shop_id, shop_items in grouped_items.items():
        shop = shop_items[0].product_info.shop
        total_amount = sum(
            (
                item.line_total
                for item in shop_items
            ),
            Decimal("0.00"),
        )

        supplier_order = SupplierOrder.objects.create(
            order=order,
            shop=shop,
            shop_name=shop.name,
            status=SupplierOrderStatus.NEW,
            total_amount=total_amount,
        )

        SupplierOrderStatusHistory.objects.create(
            supplier_order=supplier_order,
            previous_status=None,
            new_status=SupplierOrderStatus.NEW,
        )

        for item in shop_items:
            item.supplier_order = supplier_order
            item.save(
                update_fields=[
                    "supplier_order",
                    "updated_at",
                ],
            )

        supplier_orders.append(supplier_order)

    return supplier_orders


@transaction.atomic
def confirm_order(order: Order) -> Order:
    """
    формляет корзину покупателя.

    роверяет цены, наличие товара и доступность магазина,
    списывает складские остатки, разбивает заказ по магазинам
    и создаёт историю статусов.
    """

    locked_order = _load_locked_order(order)

    if not locked_order.is_basket:
        raise OrderAlreadyProcessedError

    if locked_order.is_empty:
        raise EmptyBasketError

    _validate_basket_contact(locked_order)

    items = list(
        OrderItem.objects
        .filter(order=locked_order)
        .select_related(
            "product_info__product",
            "product_info__shop",
        )
    )

    product_infos = _load_locked_product_infos(items)
    _validate_basket_items(items, product_infos)

    total_amount = sum(
        (
            item.line_total
            for item in items
        ),
        Decimal("0.00"),
    )

    for item in items:
        product_info = product_infos[item.product_info_id]
        product_info.quantity -= item.quantity
        product_info.save(
            update_fields=[
                "quantity",
                "updated_at",
            ],
        )

    _create_supplier_orders(
        locked_order,
        items,
    )

    previous_status = locked_order.status

    locked_order.status = OrderStatus.NEW
    locked_order.total_amount = total_amount
    locked_order.delivery_snapshot = _delivery_snapshot(
        locked_order.contact,
    )
    locked_order.placed_at = timezone.now()
    locked_order.save(
        update_fields=[
            "status",
            "total_amount",
            "delivery_snapshot",
            "placed_at",
            "updated_at",
        ],
    )

    OrderStatusHistory.objects.create(
        order=locked_order,
        previous_status=previous_status,
        new_status=OrderStatus.NEW,
    )

    return Order.objects.get(pk=locked_order.pk)


def _cancel_locked_order(
    order: Order,
    *,
    changed_by=None,
    comment: str = "",
) -> Order:
    if order.is_basket:
        raise OrderCancellationNotAllowedError

    if order.status == OrderStatus.CANCELED:
        raise OrderAlreadyProcessedError

    supplier_orders = list(
        SupplierOrder.objects
        .select_for_update()
        .filter(order=order)
    )

    if not supplier_orders:
        raise OrderConsistencyError(
            "У оформленного заказа отсутствуют "
            "заказы поставщиков."
        )

    active_supplier_orders = [
        supplier_order
        for supplier_order in supplier_orders
        if supplier_order.status != SupplierOrderStatus.CANCELED
    ]

    for supplier_order in active_supplier_orders:
        if not can_cancel_supplier_order(
            supplier_order.status,
        ):
            raise OrderCancellationNotAllowedError

    active_supplier_order_ids = [
        supplier_order.pk
        for supplier_order in active_supplier_orders
    ]

    items = list(
        OrderItem.objects
        .select_for_update()
        .filter(
            supplier_order_id__in=active_supplier_order_ids,
        )
    )

    product_info_ids = {
        item.product_info_id
        for item in items
    }

    product_infos = {
        product_info.pk: product_info
        for product_info in (
            ProductInfo.objects
            .select_for_update()
            .filter(pk__in=product_info_ids)
        )
    }

    for item in items:
        product_info = product_infos[item.product_info_id]
        product_info.quantity += item.quantity
        product_info.save(
            update_fields=[
                "quantity",
                "updated_at",
            ],
        )

    for supplier_order in active_supplier_orders:
        previous_status = supplier_order.status
        supplier_order.status = SupplierOrderStatus.CANCELED
        supplier_order.save(
            update_fields=[
                "status",
                "updated_at",
            ],
        )

        SupplierOrderStatusHistory.objects.create(
            supplier_order=supplier_order,
            previous_status=previous_status,
            new_status=SupplierOrderStatus.CANCELED,
            changed_by=changed_by,
            comment=comment,
        )

    previous_status = order.status
    order.status = OrderStatus.CANCELED
    order.save(
        update_fields=[
            "status",
            "updated_at",
        ],
    )

    OrderStatusHistory.objects.create(
        order=order,
        previous_status=previous_status,
        new_status=OrderStatus.CANCELED,
        changed_by=changed_by,
        comment=comment,
    )

    return Order.objects.get(pk=order.pk)


@transaction.atomic
def cancel_order(
    order: Order,
    *,
    changed_by=None,
    comment: str = "",
) -> Order:
    locked_order = _load_locked_order(order)

    return _cancel_locked_order(
        locked_order,
        changed_by=changed_by,
        comment=comment,
    )


@transaction.atomic
def update_order_status(
    order: Order,
    new_status: str,
    *,
    changed_by=None,
    comment: str = "",
) -> Order:
    try:
        normalized_status = OrderStatus(new_status)
    except ValueError as exc:
        raise InvalidOrderStatusError from exc

    locked_order = _load_locked_order(order)

    if normalized_status == OrderStatus.CANCELED:
        return _cancel_locked_order(
            locked_order,
            changed_by=changed_by,
            comment=comment,
        )

    if locked_order.is_basket:
        raise InvalidOrderTransitionError(
            "орзина должна оформляться через confirm_order."
        )

    if not can_transition_order_status(
        locked_order.status,
        normalized_status,
    ):
        raise InvalidOrderTransitionError

    previous_status = locked_order.status
    locked_order.status = normalized_status
    locked_order.save(
        update_fields=[
            "status",
            "updated_at",
        ],
    )

    OrderStatusHistory.objects.create(
        order=locked_order,
        previous_status=previous_status,
        new_status=normalized_status,
        changed_by=changed_by,
        comment=comment,
    )

    return Order.objects.get(pk=locked_order.pk)
