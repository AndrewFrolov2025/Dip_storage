from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework.response import Response

from .models import Order, OrderItem, SupplierOrder
from .serializers import (
    CheckoutSerializer,
    OrderDetailSerializer,
    OrderListSerializer,
    OrderStatusUpdateSerializer,
)
from .services import (
    cancel_order,
    checkout_order,
    change_order_status,
)


class OrderViewSet(viewsets.ModelViewSet):
    """
    API покупательских заказов.

    Покупатель видит только собственные заказы.
    Администратор может просматривать все заказы
    и изменять их статусы.
    """

    permission_classes = (
        IsAuthenticated,
    )

    http_method_names = (
        "get",
        "post",
        "patch",
        "head",
        "options",
    )

    def get_queryset(self):
        queryset = (
            Order.objects
            .select_related(
                "user",
                "contact",
            )
            .prefetch_related(
                "items",
                "supplier_orders",
                "status_history",
            )
        )

        if self.request.user.is_staff:
            return queryset

        return queryset.filter(
            user=self.request.user,
        )

    def get_serializer_class(self):
        if self.action == "list":
            return OrderListSerializer

        if self.action == "create":
            return CheckoutSerializer

        if self.action == "update_status":
            return OrderStatusUpdateSerializer

        return OrderDetailSerializer

    def create(self, request, *args, **kwargs):
        """
        Оформляет активную корзину пользователя.
        """

        serializer = self.get_serializer(
            data=request.data,
        )
        serializer.is_valid(raise_exception=True)

        data = serializer.validated_data

        try:
            with transaction.atomic():
                order = checkout_order(
                    user=request.user,
                    basket_id=data["basket_id"],
                    contact_id=data["contact_id"],
                    comment=data.get("comment", ""),
                )
        except (
            DjangoValidationError,
            ValueError,
        ) as exc:
            raise ValidationError(
                detail=getattr(exc, "message_dict", None)
                or getattr(exc, "messages", None)
                or str(exc),
            ) from exc

        response_serializer = OrderDetailSerializer(
            order,
            context=self.get_serializer_context(),
        )

        return Response(
            response_serializer.data,
            status=status.HTTP_201_CREATED,
        )

    @action(
        detail=True,
        methods=["post"],
        url_path="cancel",
    )
    def cancel(self, request, pk=None):
        """
        Отменяет заказ покупателя.
        """

        order = self.get_object()

        try:
            with transaction.atomic():
                order = cancel_order(
                    order=order,
                    actor=request.user,
                )
        except (
            DjangoValidationError,
            ValueError,
        ) as exc:
            raise ValidationError(
                detail=getattr(exc, "message_dict", None)
                or getattr(exc, "messages", None)
                or str(exc),
            ) from exc

        serializer = OrderDetailSerializer(
            order,
            context=self.get_serializer_context(),
        )

        return Response(serializer.data)

    @action(
        detail=True,
        methods=["patch"],
        url_path="status",
        permission_classes=[IsAdminUser],
    )
    def update_status(self, request, pk=None):
        """
        Изменяет статус заказа администратором.
        """

        order = self.get_object()

        serializer = OrderStatusUpdateSerializer(
            data=request.data,
        )
        serializer.is_valid(raise_exception=True)

        data = serializer.validated_data

        try:
            with transaction.atomic():
                order = change_order_status(
                    order=order,
                    new_status=data["status"],
                    changed_by=request.user,
                    comment=data.get("comment", ""),
                )
        except (
            DjangoValidationError,
            ValueError,
        ) as exc:
            raise ValidationError(
                detail=getattr(exc, "message_dict", None)
                or getattr(exc, "messages", None)
                or str(exc),
            ) from exc

        response_serializer = OrderDetailSerializer(
            order,
            context=self.get_serializer_context(),
        )

        return Response(response_serializer.data)