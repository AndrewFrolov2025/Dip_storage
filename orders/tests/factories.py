"""
Фабрики тестовых данных приложения orders.

Предназначены исключительно для автоматических тестов.

Фабрики создают связанные объекты моделей, но не заменяют
бизнес-операции сервисного слоя.
"""

from decimal import Decimal
from itertools import count

from django.contrib.auth import get_user_model
from django.utils import timezone

from products.models import (
    Category,
    Product,
    ProductInfo,
    Shop,
    ShopCategory,
)
from users.models import Contact

from orders.models import (
    Order,
    OrderItem,
    OrderStatusHistory,
    SupplierOrder,
    SupplierOrderStatusHistory,
)
from orders.states import (
    OrderStatus,
    SupplierOrderStatus,
)


User = get_user_model()


# ---------------------------------------------------------
# Счётчики уникальных тестовых значений.
# ---------------------------------------------------------

_user_sequence = count(1)
_shop_sequence = count(1)
_category_sequence = count(1)
_product_sequence = count(1)

_shop_category_external_id_sequence = count(100001)
_product_external_id_sequence = count(200001)


# ---------------------------------------------------------
# Пользователи.
# ---------------------------------------------------------

def create_user(
    *,
    email: str | None = None,
    user_type: str = "buyer",
    is_active: bool = True,
    **overrides,
):
    """
    Создаёт тестового пользователя.

    Пароль по умолчанию непригоден для аутентификации.
    Это ускоряет тесты моделей, которым не требуется вход.
    """

    number = next(_user_sequence)

    if email is None:
        email = f"orders-user-{number}@example.com"

    data = {
        "email": email,
        "first_name": "Тестовый",
        "last_name": f"Пользователь {number}",
        "middle_name": "",
        "company": "",
        "position": "",
        "type": user_type,
        "is_active": is_active,
        "is_staff": False,
        "is_superuser": False,
    }

    data.update(overrides)

    user = User(**data)

    user.set_unusable_password()
    user.save()

    return user


def create_buyer(**overrides):
    """Создаёт активного покупателя по умолчанию."""

    return create_user(
        user_type="buyer",
        **overrides,
    )


def create_supplier(**overrides):
    """Создаёт активного пользователя-поставщика."""

    return create_user(
        user_type="shop",
        **overrides,
    )


# ---------------------------------------------------------
# Контакты и данные доставки.
# ---------------------------------------------------------

def create_contact(
    *,
    user=None,
    **overrides,
) -> Contact:
    """Создаёт контакт доставки покупателя."""

    if user is None:
        user = create_buyer()

    data = {
        "user": user,
        "last_name": user.last_name,
        "first_name": user.first_name,
        "middle_name": user.middle_name,
        "email": user.email,
        "phone": "+79990000001",
        "city": "Москва",
        "street": "Тестовая",
        "house": "10",
        "structure": "",
        "building": "",
        "apartment": "15",
    }

    data.update(overrides)

    return Contact.objects.create(**data)


def build_delivery_snapshot(
    contact: Contact,
) -> dict[str, str]:
    """
    Создаёт независимый словарь данных доставки.

    Изменение исходного контакта не должно изменять
    ранее подготовленный снимок.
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


# ---------------------------------------------------------
# Магазины и категории.
# ---------------------------------------------------------

def create_shop(
    *,
    user=None,
    name: str | None = None,
    state: bool = True,
    **overrides,
) -> Shop:
    """Создаёт магазин поставщика."""

    if user is None:
        user = create_supplier()

    number = next(_shop_sequence)

    if name is None:
        name = f"Тестовый магазин {number}"

    data = {
        "user": user,
        "name": name,
        "url": f"https://shop-{number}.example.com",
        "state": state,
    }

    data.update(overrides)

    return Shop.objects.create(**data)


def create_category(
    *,
    name: str | None = None,
    **overrides,
) -> Category:
    """Создаёт категорию с уникальным названием."""

    number = next(_category_sequence)

    if name is None:
        name = f"Тестовая категория {number}"

    data = {
        "name": name,
    }

    data.update(overrides)

    return Category.objects.create(**data)


def create_shop_category(
    *,
    shop: Shop,
    category: Category,
    external_id: int | None = None,
) -> ShopCategory:
    """Создаёт связь магазина с категорией."""

    if external_id is None:
        external_id = next(
            _shop_category_external_id_sequence
        )

    return ShopCategory.objects.create(
        shop=shop,
        category=category,
        external_id=external_id,
    )


# ---------------------------------------------------------
# Товары и предложения поставщиков.
# ---------------------------------------------------------

def create_product(
    *,
    category: Category | None = None,
    name: str | None = None,
    **overrides,
) -> Product:
    """Создаёт карточку товара."""

    if category is None:
        category = create_category()

    number = next(_product_sequence)

    if name is None:
        name = f"Тестовый товар {number}"

    data = {
        "category": category,
        "name": name,
        "description": "Описание тестового товара.",
    }

    data.update(overrides)

    return Product.objects.create(**data)


def create_product_info(
    *,
    shop: Shop | None = None,
    product: Product | None = None,
    external_id: int | None = None,
    price: Decimal = Decimal("1000.00"),
    price_rrc: Decimal | None = None,
    quantity: int = 100,
    is_active: bool = True,
    **overrides,
) -> ProductInfo:
    """
    Создаёт товарное предложение поставщика.

    При необходимости создаёт магазин, товар
    и связь магазина с категорией товара.
    """

    if shop is None:
        shop = create_shop()

    if product is None:
        product = create_product()

    category = product.category

    ShopCategory.objects.get_or_create(
        shop=shop,
        category=category,
        defaults={
            "external_id": lambda: next(
                _shop_category_external_id_sequence
            ),
        },
    )

    if external_id is None:
        external_id = next(
            _product_external_id_sequence
        )

    data = {
        "shop": shop,
        "product": product,
        "external_id": external_id,
        "model": f"MODEL-{external_id}",
        "price": price,
        "price_rrc": price_rrc,
        "quantity": quantity,
        "is_active": is_active,
    }

    data.update(overrides)

    return ProductInfo.objects.create(**data)


# ---------------------------------------------------------
# Корзины и заказы покупателя.
# ---------------------------------------------------------

def create_basket(
    *,
    user=None,
    contact: Contact | None = None,
    **overrides,
) -> Order:
    """Создаёт активную корзину покупателя."""

    if user is None:
        if contact is not None:
            user = contact.user
        else:
            user = create_buyer()

    data = {
        "user": user,
        "contact": contact,
        "status": OrderStatus.BASKET,
        "delivery_snapshot": {},
        "total_amount": None,
        "placed_at": None,
        "comment": "",
    }

    data.update(overrides)

    return Order.objects.create(**data)


def create_placed_order(
    *,
    user=None,
    contact: Contact | None = None,
    status: str = OrderStatus.NEW,
    total_amount: Decimal = Decimal("1000.00"),
    **overrides,
) -> Order:
    """
    Создаёт оформленный заказ покупателя.

    Товарные позиции, заказы поставщиков и история
    статусов создаются отдельными фабриками.
    """

    if user is None:
        if contact is not None:
            user = contact.user
        else:
            user = create_buyer()

    if contact is None:
        contact = create_contact(user=user)

    data = {
        "user": user,
        "contact": contact,
        "status": status,
        "delivery_snapshot": build_delivery_snapshot(
            contact
        ),
        "total_amount": total_amount,
        "placed_at": timezone.now(),
        "comment": "",
    }

    data.update(overrides)

    return Order.objects.create(**data)


# ---------------------------------------------------------
# Заказы поставщиков.
# ---------------------------------------------------------

def create_supplier_order(
    *,
    order: Order,
    shop: Shop | None = None,
    status: str = SupplierOrderStatus.NEW,
    total_amount: Decimal = Decimal("1000.00"),
    **overrides,
) -> SupplierOrder:
    """Создаёт часть заказа конкретного поставщика."""

    if shop is None:
        shop = create_shop()

    data = {
        "order": order,
        "shop": shop,
        "shop_name": shop.name,
        "status": status,
        "total_amount": total_amount,
    }

    data.update(overrides)

    return SupplierOrder.objects.create(**data)


# ---------------------------------------------------------
# Товарные позиции.
# ---------------------------------------------------------

def create_order_item(
    *,
    order: Order,
    product_info: ProductInfo | None = None,
    supplier_order: SupplierOrder | None = None,
    quantity: int = 1,
    unit_price: Decimal | None = None,
    **overrides,
) -> OrderItem:
    """
    Создаёт товарную позицию корзины или заказа.

    Если передан заказ поставщика, автоматически
    создаваемое предложение относится к его магазину.

    Фабрика не изменяет складские остатки и итоговые
    суммы оформленного заказа.
    """

    if product_info is None:
        if supplier_order is not None:
            product_info = create_product_info(
                shop=supplier_order.shop,
            )
        else:
            product_info = create_product_info()

    if unit_price is None:
        unit_price = product_info.price

    data = {
        "order": order,
        "supplier_order": supplier_order,
        "product_info": product_info,
        "quantity": quantity,
        "unit_price": unit_price,
        "product_name": product_info.product.name,
        "shop_name": product_info.shop.name,
        "product_model": product_info.model,
        "external_id": str(product_info.external_id),
    }

    data.update(overrides)

    return OrderItem.objects.create(**data)


# ---------------------------------------------------------
# История статусов покупательского заказа.
# ---------------------------------------------------------

def create_order_history(
    *,
    order: Order,
    previous_status: str | None = None,
    new_status: str | None = None,
    changed_by=None,
    comment: str = "",
    **overrides,
) -> OrderStatusHistory:
    """Создаёт запись истории покупательского заказа."""

    if new_status is None:
        new_status = order.status

    data = {
        "order": order,
        "previous_status": previous_status,
        "new_status": new_status,
        "changed_by": changed_by,
        "comment": comment,
    }

    data.update(overrides)

    return OrderStatusHistory.objects.create(**data)


# ---------------------------------------------------------
# История статусов заказа поставщика.
# ---------------------------------------------------------

def create_supplier_order_history(
    *,
    supplier_order: SupplierOrder,
    previous_status: str | None = None,
    new_status: str = SupplierOrderStatus.NEW,
    changed_by=None,
    comment: str = "",
    **overrides,
) -> SupplierOrderStatusHistory:
    """Создаёт запись истории заказа поставщика."""

    data = {
        "supplier_order": supplier_order,
        "previous_status": previous_status,
        "new_status": new_status,
        "changed_by": changed_by,
        "comment": comment,
    }

    data.update(overrides)

    return SupplierOrderStatusHistory.objects.create(
        **data
    )