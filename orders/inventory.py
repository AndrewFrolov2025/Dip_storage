"""Складские операции. Вызываются внутри транзакции с блокировкой заказа."""

from django.db.models import F
from django.utils import timezone

from products.models import ProductInfo, Shop

from .exceptions import (
    InsufficientStockError, OrderConsistencyError, ProductUnavailableError,
    ShopUnavailableError,
)
from .models import OrderItem


def _update(queryset, quantity):
    values = {"quantity": quantity}
    if any(field.name == "updated_at" for field in ProductInfo._meta.concrete_fields):
        values["updated_at"] = timezone.now()
    return queryset.update(**values)


def lock_offers(items):
    """После позиций блокируем предложения по PK, затем магазины по PK."""
    ids = {item.product_info_id for item in items}
    offers = {
        offer.pk: offer for offer in ProductInfo.objects
        .filter(pk__in=ids).order_by("pk").select_related("product")
        .select_for_update(of=("self",), no_key=True)
    }
    if len(offers) != len(ids):
        raise ProductUnavailableError()
    shops = {
        shop.pk: shop for shop in Shop.objects
        .filter(pk__in={offer.shop_id for offer in offers.values()})
        .order_by("pk").select_for_update(no_key=True)
    }
    for item in items:
        if item.debited_quantity or item.supplier_order_id:
            raise OrderConsistencyError()
        offer = offers[item.product_info_id]
        if not offer.is_active:
            raise ProductUnavailableError()
        shop = shops.get(offer.shop_id)
        if not shop or not shop.state:
            raise ShopUnavailableError()
        offer.shop = shop
        item.product_info = offer


def debit(items):
    """Проверка и уменьшение в одном UPDATE. Позиции уже заблокированы."""
    for item in sorted(items, key=lambda row: row.product_info_id):
        if item.quantity <= 0 or item.debited_quantity:
            raise OrderConsistencyError()
        available = ProductInfo.objects.filter(
            pk=item.product_info_id, quantity__gte=item.quantity,
        )
        if _update(available, F("quantity") - item.quantity) != 1:
            raise InsufficientStockError()


def restore(order_id, part_ids):
    """Возврат только фактических списаний. Прежние заказы имеют нулевой счётчик."""
    rows = list(
        OrderItem.objects.select_for_update()
        .filter(supplier_order_id__in=part_ids, debited_quantity__gt=0)
        .order_by("product_info_id", "pk")
    )
    for item in rows:
        if item.order_id != order_id or item.debited_quantity != item.quantity:
            raise OrderConsistencyError()
        # UPDATE сам блокирует строку. Не фильтруем по активности магазина.
        offer = ProductInfo.objects.filter(pk=item.product_info_id)
        if _update(offer, F("quantity") + item.debited_quantity) != 1:
            raise OrderConsistencyError()
    if rows:
        changed = OrderItem.objects.filter(
            pk__in=[row.pk for row in rows], debited_quantity__gt=0,
        ).update(debited_quantity=0, updated_at=timezone.now())
        if changed != len(rows):
            raise OrderConsistencyError()
