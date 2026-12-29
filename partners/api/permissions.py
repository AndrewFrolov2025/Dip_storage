"""Доступ к операциям импорта."""

from django.contrib.auth import get_user_model
from rest_framework.permissions import BasePermission


class IsActiveSupplier(BasePermission):
    message = "Импорт прайс-листов доступен только активным поставщикам."

    def has_permission(self, request, view):
        user = request.user
        return (
            user.is_authenticated
            and user.is_active
            and user.type == get_user_model().Type.SHOP
        )
