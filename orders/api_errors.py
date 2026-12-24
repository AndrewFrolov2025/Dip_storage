"""Перевод доменных исключений в ответы API только для orders."""

from rest_framework.response import Response

from . import exceptions as errors


class OrderErrorMixin:
    def handle_exception(self, exc):
        if not isinstance(exc, errors.OrderError):
            return super().handle_exception(exc)
        if isinstance(exc, (
            errors.OrderNotFoundError, errors.BasketItemNotFoundError,
            errors.SupplierOrderNotFoundError,
        )):
            code = 404
        elif isinstance(exc, (
            errors.OrderAccessDeniedError, errors.SupplierOrderAccessDeniedError,
        )):
            code = 403
        elif isinstance(exc, (
            errors.InvalidQuantityError, errors.EmptyBasketError,
            errors.InvalidDeliveryContactError, errors.InvalidOrderStatusError,
            errors.InvalidSupplierOrderStatusError,
        )):
            code = 400
        else:
            code = 409
        return Response({"code": exc.code, "detail": str(exc)}, status=code)
