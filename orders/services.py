from collections import defaultdict
from decimal import Decimal
from typing import Iterable

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from products.models import ProductInfo
from users.models import Contact

from . import inventory
from .exceptions import (
    OrderCancellationNotAllowedError,
    OrderConsistencyError,
    BasketItemNotFoundError,
    EmptyBasketError,
    InsufficientStockError,
    InvalidDeliveryContactError,
    InvalidOrderStatusError,
    InvalidOrderTransitionError,
    InvalidQuantityError,
    InvalidSupplierOrderStatusError,
    InvalidSupplierOrderTransitionError,
    OrderAlreadyProcessedError,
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
    can_transition_order_status,
    summarize_supplier_order_statuses,
    can_transition_supplier_order_status,
)


def _validate_quantity(quantity: int) -> int:
    """
    Проверяет, что количество является положительным целым числом.
    """

    if isinstance(quantity, bool) or not isinstance(quantity, int):
        raise InvalidQuantityError()

    if quantity <= 0:
        raise InvalidQuantityError()

    return quantity


def get_or_create_basket(user) -> Order:
    """
    Возвращает активную корзину пользователя.

    Для каждого пользователя допускается только одна
    активная корзина.
    """

    basket, _ = Order.objects.get_or_create(
        user=user,
        status=OrderStatus.BASKET,
        defaults={
            "contact": None,
            "delivery_snapshot": {},
            "total_amount": None,
            "placed_at": None,
            "comment": "",
        },
    )

    return basket


def _get_offer_for_update(product_info_id: int) -> ProductInfo:
    """
    Загружает товарное предложение с блокировкой строки.

    Блокировка предотвращает ситуацию, когда два параллельных
    запроса одновременно изменяют остаток одного товара.
    """

    try:
        offer = (
            ProductInfo.objects
            .select_for_update(of=("self",), no_key=True)
            .select_related("product", "shop")
            .get(pk=product_info_id)
        )
    except ProductInfo.DoesNotExist as exc:
        raise ProductUnavailableError() from exc

    if not offer.is_active:
        raise ProductUnavailableError(
            "Товарное предложение отключено поставщиком."
        )

    if not offer.shop.state:
        raise ShopUnavailableError()

    return offer


def _check_stock(offer: ProductInfo, requested_quantity: int) -> None:
    """
    Проверяет наличие требуемого количества товара.
    """

    if offer.quantity < requested_quantity:
        raise InsufficientStockError(
            (
                f"Недостаточно товара «{offer.product.name}». "
                f"Доступно: {offer.quantity}."
            )
        )


@transaction.atomic
def add_item(
    *,
    user,
    product_info_id: int,
    quantity: int,
) -> OrderItem:
    """
    Добавляет товар в корзину.

    Если товар уже есть в корзине, его количество увеличивается.
    """

    quantity = _validate_quantity(quantity)
    # Как и при оформлении, сначала блокируем корзину, затем предложение.
    # Если параллельный запрос уже оформил заказ, в него нельзя добавлять товар.
    basket = get_or_create_basket(user)
    basket = (
        Order.objects.select_for_update()
        .filter(pk=basket.pk, user=user, status=OrderStatus.BASKET)
        .first()
    )
    if basket is None:
        raise OrderAlreadyProcessedError()

    offer = _get_offer_for_update(product_info_id)

    item = (
        OrderItem.objects
        .select_for_update()
        .filter(
            order=basket,
            product_info=offer,
        )
        .first()
    )

    if item is not None and item.unit_price != offer.price:
        raise OrderPriceChangedError()

    current_quantity = item.quantity if item is not None else 0
    new_quantity = current_quantity + quantity

    _check_stock(offer, new_quantity)

    if item is None:
        item = OrderItem.objects.create(
            order=basket,
            supplier_order=None,
            product_info=offer,
            quantity=new_quantity,
            unit_price=offer.price,
            product_name=offer.product.name,
            shop_name=offer.shop.name,
            product_model=offer.model,
            external_id=str(offer.external_id),
        )
    else:
        item.quantity = new_quantity
        item.save(
            update_fields=[
                "quantity",
                "updated_at",
            ]
        )

    return item


@transaction.atomic
def set_item_quantity(
    *,
    user,
    item_id: int,
    quantity: int,
) -> OrderItem:
    """
    Устанавливает точное количество товара в корзине.
    """

    quantity = _validate_quantity(quantity)

    basket = (
        Order.objects
        .select_for_update()
        .filter(
            user=user,
            status=OrderStatus.BASKET,
        )
        .first()
    )

    if basket is None:
        raise BasketItemNotFoundError()

    try:
        item = (
            OrderItem.objects
            .select_for_update()
            .get(
                pk=item_id,
                order=basket,
            )
        )
    except OrderItem.DoesNotExist as exc:
        raise BasketItemNotFoundError() from exc

    offer = _get_offer_for_update(item.product_info_id)
    _check_stock(offer, quantity)

    if offer.price != item.unit_price:
        raise OrderPriceChangedError()

    item.quantity = quantity
    item.save(
        update_fields=[
            "quantity",
            "updated_at",
        ]
    )

    return item


@transaction.atomic
def remove_item(
    *,
    user,
    item_id: int,
) -> None:
    """
    Удаляет товарную позицию из корзины.
    """

    basket = (
        Order.objects
        .select_for_update()
        .filter(
            user=user,
            status=OrderStatus.BASKET,
        )
        .first()
    )

    if basket is None:
        raise BasketItemNotFoundError()

    deleted_count, _ = OrderItem.objects.filter(
        pk=item_id,
        order=basket,
    ).delete()

    if deleted_count == 0:
        raise BasketItemNotFoundError()


def _make_delivery_snapshot(contact: Contact) -> dict[str, str]:
    """
    Создаёт независимую копию контактных данных.

    Если пользователь позднее изменит адрес,
    оформленный заказ сохранит исходный адрес.
    """

    return {
        "last_name": contact.last_name,
        "first_name": contact.first_name,
        "middle_name": contact.middle_name,
        "email": contact.email,
        "phone": contact.phone,
        "city": contact.city,
        "street": contact.street,
        "house": contact.house,
        "structure": contact.structure,
        "building": contact.building,
        "apartment": contact.apartment,
    }


def _get_checkout_contact(
    *,
    user,
    contact_id: int,
) -> Contact:
    """
    Возвращает контакт пользователя для доставки.
    """

    contact = (
        Contact.objects
        .filter(
            pk=contact_id,
            user=user,
        )
        .first()
    )

    if contact is None:
        raise InvalidDeliveryContactError()

    return contact


def _validate_checkout_items(
    items: Iterable[OrderItem],
) -> Decimal:
    """
    Проверяет позиции корзины перед оформлением
    и возвращает актуальную сумму.
    """

    total = Decimal("0.00")

    for item in items:
        offer = item.product_info

        _check_stock(offer, item.quantity)

        if offer.price != item.unit_price:
            raise OrderPriceChangedError(
                (
                    f"Цена товара «{item.product_name}» изменилась. "
                    "Обновите корзину."
                )
            )

        total += item.line_total

    return total


@transaction.atomic
def checkout(
    *,
    user,
    contact_id: int,
    comment: str = "",
) -> Order:
    """
    Оформляет корзину в заказ.

    Товары группируются по магазинам.
    Для каждого поставщика создаётся отдельный SupplierOrder.
    """

    basket = (
        Order.objects
        .select_for_update()
        .filter(
            user=user,
            status=OrderStatus.BASKET,
        )
        .first()
    )

    if basket is None:
        raise EmptyBasketError()

    items = list(
        OrderItem.objects
        .select_for_update()
        .filter(order=basket)
        .order_by("product_info_id", "id")
    )

    if not items:
        raise EmptyBasketError()

    contact = _get_checkout_contact(
        user=user,
        contact_id=contact_id,
    )

    inventory.lock_offers(items)
    total_amount = _validate_checkout_items(items)
    inventory.debit(items)

    basket.status = OrderStatus.NEW
    basket.contact = contact
    basket.delivery_snapshot = _make_delivery_snapshot(contact)
    basket.total_amount = total_amount
    basket.placed_at = timezone.now()
    basket.comment = comment or ""

    basket.save(
        update_fields=[
            "status",
            "contact",
            "delivery_snapshot",
            "total_amount",
            "placed_at",
            "comment",
            "updated_at",
        ]
    )

    items_by_shop = defaultdict(list)

    for item in items:
        items_by_shop[item.product_info.shop_id].append(item)

    for shop_id, shop_items in items_by_shop.items():
        shop = shop_items[0].product_info.shop

        supplier_total = sum(
            (
                item.line_total
                for item in shop_items
            ),
            Decimal("0.00"),
        )

        supplier_order = SupplierOrder.objects.create(
            order=basket,
            shop=shop,
            shop_name=shop.name,
            status=SupplierOrderStatus.NEW,
            total_amount=supplier_total,
        )

        changed = OrderItem.objects.filter(
            pk__in=[item.pk for item in shop_items],
            order=basket, supplier_order__isnull=True, debited_quantity=0,
        ).update(
            supplier_order=supplier_order, debited_quantity=F("quantity"),
        )
        if changed != len(shop_items):
            raise OrderConsistencyError()

        SupplierOrderStatusHistory.objects.create(
            supplier_order=supplier_order,
            previous_status=None,
            new_status=SupplierOrderStatus.NEW,
            changed_by=user,
            comment="Заказ создан.",
        )

    OrderStatusHistory.objects.create(
        order=basket,
        previous_status=None,
        new_status=OrderStatus.NEW,
        changed_by=user,
        comment="Заказ оформлен покупателем.",
    )

    return basket


@transaction.atomic
def change_order_status(
    *,
    order_id: int,
    new_status: str,
    changed_by=None,
    comment: str = "",
) -> Order:
    """
    Изменяет статус покупательского заказа.

    Метод предназначен для администратора или отдельного
    административного API.
    """

    try:
        normalized_status = OrderStatus(new_status)
    except ValueError as exc:
        raise InvalidOrderStatusError() from exc

    order = (
        Order.objects
        .select_for_update()
        .get(pk=order_id)
    )

    if order.status == OrderStatus.BASKET:
        raise InvalidOrderTransitionError(
            "Корзину нельзя переводить в статус вручную. "
            "Используйте checkout()."
        )

    if not can_transition_order_status(
        order.status,
        normalized_status,
    ):
        raise InvalidOrderTransitionError()

    if normalized_status == OrderStatus.CANCELED:
        parts = list(order.supplier_orders.select_for_update().order_by("pk"))
        active = [p for p in parts if p.status != SupplierOrderStatus.CANCELED]
        if parts and not summarize_supplier_order_statuses(
            p.status for p in parts
        ).can_cancel_all:
            raise OrderCancellationNotAllowedError()
        inventory.restore(order.pk, [p.pk for p in active])
        for part in active:
            _save_part_status(part, SupplierOrderStatus.CANCELED, changed_by, comment)

    previous_status = order.status
    order.status = normalized_status

    order.save(
        update_fields=[
            "status",
            "updated_at",
        ]
    )

    OrderStatusHistory.objects.create(
        order=order,
        previous_status=previous_status,
        new_status=normalized_status,
        changed_by=changed_by,
        comment=comment or "",
    )

    return order


@transaction.atomic
def change_supplier_order_status(
    *,
    supplier_order_id: int,
    new_status: str,
    changed_by=None,
    comment: str = "",
) -> SupplierOrder:
    """
    Изменяет статус части заказа поставщика.
    """

    try:
        normalized_status = SupplierOrderStatus(new_status)
    except ValueError as exc:
        raise InvalidSupplierOrderStatusError() from exc

    if normalized_status == SupplierOrderStatus.CANCELED:
        order_id = SupplierOrder.objects.values_list("order_id", flat=True).get(
            pk=supplier_order_id,
        )
        parent = Order.objects.select_for_update().get(pk=order_id)
        parts = list(parent.supplier_orders.select_for_update().order_by("pk"))
        part = next((p for p in parts if p.pk == supplier_order_id), None)
        if part is None:
            raise OrderConsistencyError()
        if not can_transition_supplier_order_status(part.status, normalized_status):
            raise InvalidSupplierOrderTransitionError()
        inventory.restore(order_id, [part.pk])
        updated = _save_part_status(part, normalized_status, changed_by, comment)
        sync_order(parent, parts, changed_by, "Изменён статус выполнения заказа.")
        return updated

    supplier_order = (
        SupplierOrder.objects
        .select_for_update()
        .get(pk=supplier_order_id)
    )

    if not can_transition_supplier_order_status(
        supplier_order.status,
        normalized_status,
    ):
        raise InvalidSupplierOrderTransitionError()

    return _save_part_status(supplier_order, normalized_status, changed_by, comment)


def _save_part_status(supplier_order, normalized_status, changed_by, comment):
    previous_status = supplier_order.status
    supplier_order.status = normalized_status

    supplier_order.save(
        update_fields=[
            "status",
            "updated_at",
        ]
    )

    SupplierOrderStatusHistory.objects.create(
        supplier_order=supplier_order,
        previous_status=previous_status,
        new_status=normalized_status,
        changed_by=changed_by,
        comment=comment or "",
    )

    return supplier_order


def sync_order(order, parts, actor, comment):
    """При частичной отмене итог может перескочить сразу несколько этапов."""
    target = summarize_supplier_order_statuses(p.status for p in parts).status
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
