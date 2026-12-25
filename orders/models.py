from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q

from .states import (
    OrderStatus,
    OrderStatusSummary,
    SupplierOrderStatus,
    can_cancel_supplier_order,
    can_transition_supplier_order_status,
    is_final_supplier_order_status,
    summarize_supplier_order_statuses,
)


class Order(models.Model):
    """
    Корзина и заказ покупателя.

    Пока заказ находится в статусе BASKET,
    пользователь может изменять его состав.

    После оформления сохраняются итоговая стоимость
    и снимок контактных данных получателя.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="orders",
        verbose_name="Покупатель",
    )

    contact = models.ForeignKey(
        "users.Contact",
        on_delete=models.SET_NULL,
        related_name="orders",
        null=True,
        blank=True,
        verbose_name="Контакт доставки",
    )

    status = models.CharField(
        max_length=32,
        choices=OrderStatus.choices,
        default=OrderStatus.BASKET,
        db_index=True,
        verbose_name="Статус заказа",
    )

    delivery_snapshot = models.JSONField(
        default=dict,
        blank=True,
        verbose_name="Снимок данных доставки",
        help_text=(
            "Контактные данные получателя и адрес доставки "
            "на момент оформления заказа."
        ),
    )

    total_amount = models.DecimalField(
        max_digits=24,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[
            MinValueValidator(Decimal("0.00")),
        ],
        verbose_name="Итоговая стоимость",
        help_text=(
            "Фиксируется при оформлении заказа. "
            "Для активной корзины не устанавливается."
        ),
    )

    comment = models.TextField(
        blank=True,
        default="",
        verbose_name="Комментарий покупателя",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Дата создания",
    )

    updated_at = models.DateTimeField(
        auto_now=True,
        verbose_name="Дата изменения",
    )

    placed_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Дата оформления",
    )

    class Meta:
        verbose_name = "Заказ"
        verbose_name_plural = "Заказы"

        ordering = (
            "-created_at",
            "-id",
        )

        indexes = [
            models.Index(
                fields=["user", "-created_at"],
                name="order_user_created_idx",
            ),
            models.Index(
                fields=["status", "-created_at"],
                name="order_status_created_idx",
            ),
            models.Index(
                fields=["user", "status"],
                name="order_user_status_idx",
            ),
        ]

        constraints = [
            models.UniqueConstraint(
                fields=["user"],
                condition=Q(
                    status=OrderStatus.BASKET,
                ),
                name="order_unique_user_basket",
            ),
            models.CheckConstraint(
                condition=Q(
                    status__in=OrderStatus.values,
                ),
                name="order_valid_status",
            ),
            models.CheckConstraint(
                condition=(
                    Q(total_amount__isnull=True)
                    | Q(total_amount__gte=Decimal("0.00"))
                ),
                name="order_total_non_negative",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        status=OrderStatus.BASKET,
                        placed_at__isnull=True,
                        total_amount__isnull=True,
                    )
                    | (
                        ~Q(status=OrderStatus.BASKET)
                        & Q(placed_at__isnull=False)
                        & Q(total_amount__isnull=False)
                    )
                ),
                name="order_checkout_consistency",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status=OrderStatus.BASKET)
                    | ~Q(delivery_snapshot={})
                ),
                name="order_delivery_required",
            ),
        ]

    def __str__(self):
        if self.is_basket:
            return f"Корзина пользователя #{self.user_id}"

        return (
            f"Заказ №{self.pk} — "
            f"{self.get_status_display()}"
        )

    def clean(self):
        """
        Дополнительная валидация данных заказа.

        Проверяет принадлежность контакта покупателю
        и наличие снимка данных оформленного заказа.
        """

        super().clean()

        errors = {}

        if self.contact_id and self.user_id:
            contact_model = (
                self._meta
                .get_field("contact")
                .remote_field
                .model
            )

            contact_exists = contact_model.objects.filter(
                pk=self.contact_id,
                user_id=self.user_id,
            ).exists()

            if not contact_exists:
                errors["contact"] = (
                    "Контакт доставки должен принадлежать "
                    "покупателю."
                )

        if not isinstance(self.delivery_snapshot, dict):
            errors["delivery_snapshot"] = (
                "Данные доставки должны быть словарём."
            )

        elif not self.is_basket and not self.delivery_snapshot:
            errors["delivery_snapshot"] = (
                "Для оформленного заказа необходимо "
                "сохранить данные доставки."
            )

        if errors:
            raise ValidationError(errors)

    @property
    def is_basket(self) -> bool:
        """
        Проверяет, является ли заказ активной корзиной.
        """

        return self.status == OrderStatus.BASKET

    @property
    def is_placed(self) -> bool:
        """
        Проверяет, был ли заказ оформлен.
        """

        return self.placed_at is not None

    @property
    def total(self) -> Decimal:
        """
        Возвращает стоимость корзины или заказа.

        Для корзины вычисляет стоимость всех позиций.
        Для оформленного заказа возвращает сохранённую сумму.
        """

        if self.is_basket:
            return self.calculate_total()

        if self.total_amount is None:
            raise ValueError(
                "У оформленного заказа отсутствует "
                "итоговая стоимость."
            )

        return self.total_amount

    def calculate_total(self) -> Decimal:
        """
        Рассчитывает стоимость всех товарных позиций.
        """

        if self.pk is None:
            return Decimal("0.00")

        return sum(
            (
                item.line_total
                for item in self.items.all()
            ),
            Decimal("0.00"),
        )

    @property
    def items_count(self) -> int:
        """
        Возвращает количество уникальных товарных позиций.
        """

        if self.pk is None:
            return 0

        return self.items.count()

    @property
    def total_quantity(self) -> int:
        """
        Возвращает общее количество единиц товаров.
        """

        if self.pk is None:
            return 0

        return sum(
            item.quantity
            for item in self.items.all()
        )

    @property
    def is_empty(self) -> bool:
        """
        Проверяет отсутствие товаров в заказе.
        """

        if self.pk is None:
            return True

        return not self.items.exists()

    @property
    def supplier_orders_count(self) -> int:
        """
        Возвращает количество частей заказа поставщиков.
        """

        if self.pk is None:
            return 0

        return self.supplier_orders.count()

    def get_supplier_status_summary(
        self,
    ) -> OrderStatusSummary:
        """
        Рассчитывает общее состояние заказа
        на основании статусов поставщиков.

        Не изменяет сохранённый статус заказа.
        """

        if self.pk is None or self.is_basket:
            raise ValueError(
                "Расчёт статусов поставщиков доступен "
                "только для оформленного заказа."
            )

        return summarize_supplier_order_statuses(
            supplier_order.status
            for supplier_order in self.supplier_orders.all()
        )

    @property
    def is_partially_canceled(self) -> bool:
        """
        Проверяет наличие частично отменённых
        заказов поставщиков.
        """

        if self.pk is None or self.is_basket:
            return False

        return (
            self.get_supplier_status_summary()
            .is_partially_canceled
        )

    @property
    def fulfillment_amount(self) -> Decimal:
        """
        Возвращает стоимость неотменённых
        частей оформленного заказа.

        Для корзины возвращает её текущую стоимость.
        """

        if self.is_basket:
            return self.calculate_total()

        if self.pk is None:
            raise ValueError(
                "Оформленный заказ должен быть сохранён."
            )

        supplier_orders = list(
            self.supplier_orders.all()
        )

        if not supplier_orders:
            raise ValueError(
                "У оформленного заказа отсутствуют "
                "заказы поставщиков."
            )

        return sum(
            (
                supplier_order.total_amount
                for supplier_order in supplier_orders
                if (
                    supplier_order.status
                    != SupplierOrderStatus.CANCELED
                )
            ),
            Decimal("0.00"),
        )



class SupplierOrder(models.Model):
    """
    Часть покупательского заказа,
    предназначенная конкретному поставщику.

    Создаётся при оформлении корзины.

    Позволяет поставщикам независимо обрабатывать
    товары одного покупательского заказа.
    """

    order = models.ForeignKey(
        Order,
        on_delete=models.PROTECT,
        related_name="supplier_orders",
        verbose_name="Заказ покупателя",
    )

    shop = models.ForeignKey(
        "products.Shop",
        on_delete=models.PROTECT,
        related_name="supplier_orders",
        verbose_name="Магазин поставщика",
    )

    shop_name = models.CharField(
        max_length=255,
        verbose_name="Наименование магазина",
        help_text=(
            "Название магазина на момент "
            "оформления заказа."
        ),
    )

    status = models.CharField(
        max_length=32,
        choices=SupplierOrderStatus.choices,
        default=SupplierOrderStatus.NEW,
        db_index=True,
        verbose_name="Статус заказа поставщика",
    )

    total_amount = models.DecimalField(
        max_digits=24,
        decimal_places=2,
        validators=[
            MinValueValidator(Decimal("0.00")),
        ],
        verbose_name="Итоговая стоимость",
        help_text=(
            "Стоимость товаров данного поставщика "
            "на момент оформления заказа."
        ),
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Дата создания",
    )

    updated_at = models.DateTimeField(
        auto_now=True,
        verbose_name="Дата изменения",
    )

    class Meta:
        verbose_name = "Заказ поставщика"
        verbose_name_plural = "Заказы поставщиков"

        ordering = (
            "-created_at",
            "-id",
        )

        indexes = [
            models.Index(
                fields=["shop", "-created_at"],
                name="supord_shop_created_idx",
            ),
            models.Index(
                fields=["shop", "status", "-created_at"],
                name="supord_shop_status_idx",
            ),
            models.Index(
                fields=["status", "-created_at"],
                name="supord_status_created_idx",
            ),
        ]

        constraints = [
            models.UniqueConstraint(
                fields=["order", "shop"],
                name="supord_unique_order_shop",
            ),
            models.CheckConstraint(
                condition=Q(
                    status__in=SupplierOrderStatus.values,
                ),
                name="supord_valid_status",
            ),
            models.CheckConstraint(
                condition=Q(
                    total_amount__gte=Decimal("0.00"),
                ),
                name="supord_total_non_negative",
            ),
            models.CheckConstraint(
                condition=~Q(shop_name=""),
                name="supord_shop_name_required",
            ),
        ]

    def __str__(self):
        return (
            f"Заказ поставщика №{self.pk} — "
            f"{self.shop_name} "
            f"(заказ №{self.order_id})"
        )

    def clean(self):
        """
        Дополнительная проверка данных
        заказа поставщика.
        """

        super().clean()

        errors = {}

        if self.order_id is not None:
            is_basket = Order.objects.filter(
                pk=self.order_id,
                status=OrderStatus.BASKET,
            ).exists()

            if is_basket:
                errors["order"] = (
                    "Нельзя создать заказ поставщика "
                    "для активной корзины."
                )

        if (
            isinstance(self.shop_name, str)
            and not self.shop_name.strip()
        ):
            errors["shop_name"] = (
                "Название магазина не может быть пустым."
            )

        if errors:
            raise ValidationError(errors)

    @property
    def is_final(self) -> bool:
        """
        Проверяет, завершена ли обработка
        заказа поставщика.
        """

        return is_final_supplier_order_status(
            self.status,
        )

    @property
    def can_be_canceled(self) -> bool:
        """
        Проверяет возможность отмены
        заказа поставщика.
        """

        return can_cancel_supplier_order(
            self.status,
        )

    def can_transition_to(
        self,
        new_status: str,
    ) -> bool:
        """
        Проверяет возможность перехода
        в указанный статус.
        """

        return can_transition_supplier_order_status(
            self.status,
            new_status,
        )

    @property
    def total(self) -> Decimal:
        """
        Возвращает зафиксированную стоимость
        заказа поставщика.
        """

        if self.total_amount is None:
            raise ValueError(
                "У заказа поставщика отсутствует "
                "итоговая стоимость."
            )

        return self.total_amount

    def calculate_total(self) -> Decimal:
        """
        Рассчитывает стоимость всех позиций
        данного поставщика.
        """

        if self.pk is None:
            return Decimal("0.00")

        return sum(
            (
                item.line_total
                for item in self.items.all()
            ),
            Decimal("0.00"),
        )

    @property
    def items_count(self) -> int:
        """
        Возвращает количество уникальных
        товарных позиций поставщика.
        """

        if self.pk is None:
            return 0

        return self.items.count()

    @property
    def total_quantity(self) -> int:
        """
        Возвращает общее количество единиц
        товаров поставщика.
        """

        if self.pk is None:
            return 0

        return sum(
            item.quantity
            for item in self.items.all()
        )

    @property
    def is_empty(self) -> bool:
        """
        Проверяет отсутствие товарных позиций.
        """

        if self.pk is None:
            return True

        return not self.items.exists()


class OrderItem(models.Model):
    """
    Товарная позиция корзины или оформленного заказа.

    Связывает заказ с конкретным предложением поставщика.

    После оформления дополнительно связывается
    с соответствующим заказом поставщика.

    Цена и информация о товаре сохраняются отдельно,
    чтобы изменения каталога не влияли на историю заказов.
    """

    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="items",
        verbose_name="Заказ",
    )

    supplier_order = models.ForeignKey(
        SupplierOrder,
        on_delete=models.PROTECT,
        related_name="items",
        null=True,
        blank=True,
        verbose_name="Заказ поставщика",
        help_text=(
            "Заполняется при оформлении заказа. "
            "Для товаров активной корзины отсутствует."
        ),
    )

    product_info = models.ForeignKey(
        "products.ProductInfo",
        on_delete=models.PROTECT,
        related_name="order_items",
        verbose_name="Предложение поставщика",
    )

    quantity = models.PositiveIntegerField(
        default=1,
        validators=[
            MinValueValidator(1),
        ],
        verbose_name="Количество",
    )

    debited_quantity = models.PositiveIntegerField(
        default=0,
        editable=False,
        verbose_name="Списано со склада",
        help_text="Ноль для корзин, прежних заказов и возвращённых позиций.",
    )

    unit_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[
            MinValueValidator(Decimal("0.00")),
        ],
        verbose_name="Цена за единицу",
        help_text=(
            "Цена предложения, зафиксированная "
            "в товарной позиции."
        ),
    )

    product_name = models.TextField(
        verbose_name="Наименование товара",
        help_text=(
            "Сохранённое наименование товара."
        ),
    )

    shop_name = models.TextField(
        verbose_name="Наименование магазина",
        help_text=(
            "Сохранённое наименование поставщика."
        ),
    )

    product_model = models.CharField(
        max_length=255,
        blank=True,
        default="",
        verbose_name="Модель товара",
    )

    external_id = models.CharField(
        max_length=255,
        blank=True,
        default="",
        verbose_name="Идентификатор товара поставщика",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Дата добавления",
    )

    updated_at = models.DateTimeField(
        auto_now=True,
        verbose_name="Дата изменения",
    )

    class Meta:
        verbose_name = "Позиция заказа"
        verbose_name_plural = "Позиции заказов"

        ordering = (
            "created_at",
            "id",
        )

        constraints = [
            models.UniqueConstraint(
                fields=[
                    "order",
                    "product_info",
                ],
                name="order_item_unique_offer",
            ),
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="order_item_quantity_positive",
            ),
            models.CheckConstraint(
                condition=(
                    Q(debited_quantity=0)
                    | (Q(debited_quantity=F("quantity")) & Q(supplier_order__isnull=False))
                ),
                name="order_item_debit_valid",
            ),
            models.CheckConstraint(
                condition=Q(
                    unit_price__gte=Decimal("0.00"),
                ),
                name="order_item_price_non_negative",
            ),
            models.CheckConstraint(
                condition=~Q(product_name=""),
                name="order_item_product_required",
            ),
            models.CheckConstraint(
                condition=~Q(shop_name=""),
                name="order_item_shop_required",
            ),
        ]

    def __str__(self):
        return (
            f"{self.product_name} — "
            f"{self.quantity} шт. "
            f"(заказ №{self.order_id})"
        )

    def clean(self):
        """
        Проверяет согласованность товарной позиции
        с общим заказом и заказом поставщика.
        """

        super().clean()

        errors = {}

        order_status = None

        if self.order_id is not None:
            order_status = (
                Order.objects
                .filter(pk=self.order_id)
                .values_list("status", flat=True)
                .first()
            )

        if order_status == OrderStatus.BASKET:
            if self.supplier_order_id is not None:
                errors["supplier_order"] = (
                    "Позиция активной корзины не может "
                    "иметь заказ поставщика."
                )

        elif order_status is not None:
            if self.supplier_order_id is None:
                errors["supplier_order"] = (
                    "Позиция оформленного заказа должна "
                    "иметь заказ поставщика."
                )

        if self.supplier_order_id is not None:
            supplier_data = (
                SupplierOrder.objects
                .filter(pk=self.supplier_order_id)
                .values("order_id", "shop_id")
                .first()
            )

            if supplier_data is not None:
                if supplier_data["order_id"] != self.order_id:
                    errors["supplier_order"] = (
                        "Заказ поставщика должен относиться "
                        "к тому же покупательскому заказу."
                    )

                elif self.product_info_id is not None:
                    product_info_model = (
                        self._meta
                        .get_field("product_info")
                        .remote_field
                        .model
                    )

                    is_valid_offer = (
                        product_info_model.objects.filter(
                            pk=self.product_info_id,
                            shop_id=supplier_data["shop_id"],
                        ).exists()
                    )

                    if not is_valid_offer:
                        errors["product_info"] = (
                            "Товарное предложение должно "
                            "принадлежать магазину "
                            "соответствующего поставщика."
                        )

        if errors:
            raise ValidationError(errors)

    @property
    def line_total(self) -> Decimal:
        """
        Возвращает стоимость товарной позиции.
        """

        return self.unit_price * self.quantity


class OrderStatusHistory(models.Model):
    """
    История изменения статусов заказа.

    Сохраняет предыдущий и новый статусы,
    инициатора изменения и дату события.
    """

    order = models.ForeignKey(
        Order,
        on_delete=models.PROTECT,
        related_name="status_history",
        verbose_name="Заказ",
    )

    previous_status = models.CharField(
        max_length=32,
        choices=OrderStatus.choices,
        null=True,
        blank=True,
        verbose_name="Предыдущий статус",
    )

    new_status = models.CharField(
        max_length=32,
        choices=OrderStatus.choices,
        verbose_name="Новый статус",
    )

    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="order_status_changes",
        verbose_name="Инициатор изменения",
    )

    comment = models.TextField(
        blank=True,
        default="",
        verbose_name="Комментарий",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Дата изменения статуса",
    )

    class Meta:
        verbose_name = "История статуса заказа"
        verbose_name_plural = "История статусов заказов"

        ordering = (
            "-created_at",
            "-id",
        )

        indexes = [
            models.Index(
                fields=["order", "-created_at"],
                name="order_history_created_idx",
            ),
            models.Index(
                fields=["new_status", "-created_at"],
                name="order_history_status_idx",
            ),
        ]

        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(previous_status__isnull=True)
                    | Q(
                        previous_status__in=OrderStatus.values,
                    )
                ),
                name="order_history_valid_previous",
            ),
            models.CheckConstraint(
                condition=Q(
                    new_status__in=OrderStatus.values,
                ),
                name="order_history_valid_new",
            ),
            models.CheckConstraint(
                condition=(
                    Q(previous_status__isnull=True)
                    | ~Q(
                        previous_status=F("new_status"),
                    )
                ),
                name="order_history_status_changed",
            ),
        ]

    def __str__(self):
        previous_status = (
            self.get_previous_status_display()
            if self.previous_status
            else "Создание"
        )

        return (
            f"Заказ №{self.order_id}: "
            f"{previous_status} → "
            f"{self.get_new_status_display()}"
        )



class SupplierOrderStatusHistory(models.Model):
    """
    История изменения статусов заказа поставщика.

    Сохраняет предыдущий и новый статусы,
    инициатора изменения и дату события.
    """

    supplier_order = models.ForeignKey(
        SupplierOrder,
        on_delete=models.PROTECT,
        related_name="status_history",
        verbose_name="Заказ поставщика",
    )

    previous_status = models.CharField(
        max_length=32,
        choices=SupplierOrderStatus.choices,
        null=True,
        blank=True,
        verbose_name="Предыдущий статус",
    )

    new_status = models.CharField(
        max_length=32,
        choices=SupplierOrderStatus.choices,
        verbose_name="Новый статус",
    )

    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="supplier_order_status_changes",
        verbose_name="Инициатор изменения",
    )

    comment = models.TextField(
        blank=True,
        default="",
        verbose_name="Комментарий",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Дата изменения статуса",
    )

    class Meta:
        verbose_name = "История статуса заказа поставщика"
        verbose_name_plural = (
            "История статусов заказов поставщиков"
        )

        ordering = (
            "-created_at",
            "-id",
        )

        indexes = [
            models.Index(
                fields=["supplier_order", "-created_at"],
                name="suphist_order_created_idx",
            ),
            models.Index(
                fields=["new_status", "-created_at"],
                name="suphist_status_created_idx",
            ),
        ]

        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(previous_status__isnull=True)
                    | Q(
                        previous_status__in=(
                            SupplierOrderStatus.values
                        ),
                    )
                ),
                name="suphist_valid_previous",
            ),
            models.CheckConstraint(
                condition=Q(
                    new_status__in=SupplierOrderStatus.values,
                ),
                name="suphist_valid_new",
            ),
            models.CheckConstraint(
                condition=(
                    Q(previous_status__isnull=True)
                    | ~Q(
                        previous_status=F("new_status"),
                    )
                ),
                name="suphist_status_changed",
            ),
            models.CheckConstraint(
                condition=(
                    Q(previous_status__isnull=False)
                    | Q(
                        new_status=SupplierOrderStatus.NEW,
                    )
                ),
                name="suphist_initial_status",
            ),
            models.UniqueConstraint(
                fields=["supplier_order"],
                condition=Q(previous_status__isnull=True),
                name="suphist_unique_initial",
            ),
        ]

    def __str__(self):
        previous_status = (
            self.get_previous_status_display()
            if self.previous_status
            else "Создание"
        )

        return (
            f"Заказ поставщика №{self.supplier_order_id}: "
            f"{previous_status} → "
            f"{self.get_new_status_display()}"
        )

    def clean(self):
        """
        Проверяет корректность перехода
        между статусами заказа поставщика.
        """

        super().clean()

        if self.previous_status is None:
            if self.new_status != SupplierOrderStatus.NEW:
                raise ValidationError(
                    {
                        "new_status": (
                            "Первоначальный статус заказа "
                            "поставщика должен быть «Новый»."
                        ),
                    }
                )

            return

        if not can_transition_supplier_order_status(
            self.previous_status,
            self.new_status,
        ):
            raise ValidationError(
                {
                    "new_status": (
                        "Недопустимый переход между "
                        "статусами заказа поставщика."
                    ),
                }
            )
