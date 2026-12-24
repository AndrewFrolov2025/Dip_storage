"""
Исключения бизнес-логики приложения заказов.
"""


class OrderError(Exception):

    code = "order_error"
    default_message = "Ошибка при выполнении операции с заказом."

    def __init__(self, message: str | None = None) -> None:
        self.message = message or self.default_message
        super().__init__(self.message)


class OrderNotFoundError(OrderError):

    code = "order_not_found"
    default_message = "Заказ не найден."


class OrderAccessDeniedError(OrderError):

    code = "order_access_denied"
    default_message = "Недостаточно прав для работы с заказом."


class InvalidOrderStatusError(OrderError):

    code = "invalid_order_status"
    default_message = "Указан недопустимый статус заказа."


class InvalidOrderTransitionError(OrderError):

    code = "invalid_order_transition"
    default_message = "Недопустимый переход между статусами заказа."


class OrderAlreadyProcessedError(OrderError):

    code = "order_already_processed"
    default_message = "Заказ уже был обработан."


class BasketError(OrderError):

    code = "basket_error"
    default_message = "Ошибка при выполнении операции с корзиной."


class EmptyBasketError(BasketError):

    code = "empty_basket"
    default_message = "Невозможно оформить пустую корзину."


class BasketItemNotFoundError(BasketError):

    code = "basket_item_not_found"
    default_message = "Позиция корзины не найдена."


class InvalidQuantityError(BasketError):

    code = "invalid_quantity"
    default_message = (
        "Количество товара должно быть положительным целым числом."
    )


class ProductUnavailableError(OrderError):

    code = "product_unavailable"
    default_message = "Товар недоступен для заказа."


class ShopUnavailableError(OrderError):

    code = "shop_unavailable"
    default_message = "Поставщик временно не принимает заказы."


class InsufficientStockError(OrderError):

    code = "insufficient_stock"
    default_message = "Недостаточно товара на складе."


class InvalidDeliveryContactError(OrderError):

    code = "invalid_delivery_contact"
    default_message = "Указаны недопустимые контактные данные доставки."


class OrderPriceChangedError(OrderError):

    code = "order_price_changed"
    default_message = (
        "Стоимость товара изменилась. "
        "Обновите корзину перед оформлением заказа."
    )



class SupplierOrderError(OrderError):

    code = "supplier_order_error"
    default_message = (
        "Ошибка при выполнении операции "
        "с заказом поставщика."
    )


class SupplierOrderNotFoundError(SupplierOrderError):

    code = "supplier_order_not_found"
    default_message = "Заказ поставщика не найден."


class SupplierOrderAccessDeniedError(SupplierOrderError):

    code = "supplier_order_access_denied"
    default_message = (
        "Недостаточно прав для работы "
        "с заказом поставщика."
    )


class InvalidSupplierOrderStatusError(SupplierOrderError):

    code = "invalid_supplier_order_status"
    default_message = (
        "Указан недопустимый статус заказа поставщика."
    )


class InvalidSupplierOrderTransitionError(SupplierOrderError):

    code = "invalid_supplier_order_transition"
    default_message = (
        "Недопустимый переход между статусами "
        "заказа поставщика."
    )


class SupplierOrderAlreadyProcessedError(SupplierOrderError):

    code = "supplier_order_already_processed"
    default_message = (
        "Заказ поставщика уже был обработан."
    )


class OrderCancellationNotAllowedError(OrderError):

    code = "order_cancellation_not_allowed"
    default_message = (
        "Отмена заказа невозможна "
        "на текущем этапе обработки."
    )


class OrderConsistencyError(OrderError):

    code = "order_consistency_error"
    default_message = (
        "Нарушена целостность данных заказа."
    )