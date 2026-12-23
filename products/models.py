from decimal import Decimal

from django.core.validators import MinValueValidator
from django.conf import settings
from django.db import models
from django.db.models import Q


class Shop(models.Model):
    """Магазин поставщика."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="shop",
        verbose_name="Поставщик",
    )

    name = models.CharField(
        max_length=255,
        verbose_name="Название магазина",
    )

    url = models.URLField(
        max_length=500,
        blank=True,
        verbose_name="Сайт магазина",
    )

    state = models.BooleanField(
        default=True,
        db_index=True,
        verbose_name="Приём заказов",
        help_text="Определяет возможность оформления заказов.",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Дата создания",
    )

    updated_at = models.DateTimeField(
        auto_now=True,
        verbose_name="Дата обновления",
    )

    class Meta:
        verbose_name = "Магазин"
        verbose_name_plural = "Магазины"
        ordering = ["name", "id"]

    def __str__(self):
        return self.name

    def enable_orders(self):
        """Включить приём заказов."""

        if not self.state:
            self.state = True
            self.save(
                update_fields=["state", "updated_at"]
            )

    def disable_orders(self):
        """Отключить приём заказов."""

        if self.state:
            self.state = False
            self.save(
                update_fields=["state", "updated_at"]
            )


class Category(models.Model):
    """Категория товаров."""

    name = models.CharField(
        max_length=255,
        unique=True,
        verbose_name="Название категории",
    )

    shops = models.ManyToManyField(
        Shop,
        through="ShopCategory",
        related_name="categories",
        blank=True,
        verbose_name="Магазины",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Дата создания",
    )

    updated_at = models.DateTimeField(
        auto_now=True,
        verbose_name="Дата обновления",
    )

    class Meta:
        verbose_name = "Категория"
        verbose_name_plural = "Категории"
        ordering = ["name", "id"]

    def __str__(self):
        return self.name


class ShopCategory(models.Model):
    """Связь магазина с категорией поставщика."""

    shop = models.ForeignKey(
        Shop,
        on_delete=models.CASCADE,
        related_name="shop_categories",
        verbose_name="Магазин",
    )

    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="shop_categories",
        verbose_name="Категория",
    )

    external_id = models.PositiveBigIntegerField(
        verbose_name="ID категории поставщика",
        help_text="Идентификатор категории из прайс-листа поставщика.",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Дата создания",
    )

    class Meta:
        verbose_name = "Категория магазина"
        verbose_name_plural = "Категории магазинов"

        constraints = [
            models.UniqueConstraint(
                fields=["shop", "external_id"],
                name="unique_shop_category_external_id",
            ),
            models.UniqueConstraint(
                fields=["shop", "category"],
                name="unique_shop_category",
            ),
        ]

    def __str__(self):
        return f"{self.shop.name} — {self.category.name}"


class Product(models.Model):
    """
    Товар в общем каталоге.

    Содержит информацию о товаре, которая не зависит
    от конкретного поставщика.

    Цены, остатки и внешние идентификаторы хранятся
    в модели ProductInfo.
    """

    name = models.CharField(
        max_length=255,
        verbose_name="Наименование товара",
        db_index=True,
    )

    description = models.TextField(
        verbose_name="Описание товара",
        blank=True,
        default="",
    )

    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="products",
        verbose_name="Категория",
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
        verbose_name = "Товар"
        verbose_name_plural = "Товары"

        ordering = (
            "name",
            "id",
        )

        indexes = [
            models.Index(
                fields=["category", "name"],
                name="product_category_name_idx",
            ),
        ]

    def __str__(self):
        """Строковое представление товара."""

        return self.name


class ProductInfo(models.Model):
    """
    Предложение товара конкретного поставщика.

    Хранит внешний идентификатор, модель товара,
    стоимость, рекомендованную розничную цену
    и доступное количество товара на складе.
    """

    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name="offers",
        verbose_name="Товар",
    )

    shop = models.ForeignKey(
        Shop,
        on_delete=models.PROTECT,
        related_name="product_infos",
        verbose_name="Магазин",
    )

    external_id = models.PositiveBigIntegerField(
        verbose_name="Внешний ID товара",
        help_text="Идентификатор товара в прайс-листе поставщика.",
    )

    model = models.CharField(
        max_length=255,
        verbose_name="Модель товара",
        blank=True,
        default="",
    )

    price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        verbose_name="Цена",
        validators=[
            MinValueValidator(Decimal("0.00")),
        ],
    )

    price_rrc = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        verbose_name="Рекомендованная розничная цена",
        null=True,
        blank=True,
        validators=[
            MinValueValidator(Decimal("0.00")),
        ],
    )

    quantity = models.PositiveIntegerField(
        verbose_name="Количество на складе",
        default=0,
    )

    is_active = models.BooleanField(
        verbose_name="Активно",
        default=True,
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
        verbose_name = "Предложение поставщика"
        verbose_name_plural = "Предложения поставщиков"

        ordering = (
            "id",
        )

        constraints = [
            models.UniqueConstraint(
                fields=["shop", "external_id"],
                name="unique_shop_external_product",
            ),
            models.CheckConstraint(
                condition=Q(price__gte=0),
                name="product_info_price_gte_zero",
            ),
            models.CheckConstraint(
                condition=(
                    Q(price_rrc__isnull=True)
                    | Q(price_rrc__gte=0)
                ),
                name="product_info_rrc_gte_zero",
            ),
        ]

        indexes = [
            models.Index(
                fields=["shop", "is_active"],
                name="prodinfo_shop_active_idx",
            ),
            models.Index(
                fields=["product", "price"],
                name="prodinfo_product_price_idx",
            ),
            models.Index(
                fields=["price"],
                condition=Q(
                    is_active=True,
                    quantity__gt=0,
                ),
                name="prodinfo_available_price_idx",
            ),
        ]

    def __str__(self):
        """Строковое представление предложения."""

        return (
            f"{self.product.name} — "
            f"{self.shop.name} "
            f"({self.price} руб.)"
        )

    @property
    def is_available(self):
        """
        Проверяет доступность предложения для заказа.

        Предложение доступно, если:
        - оно активно;
        - товар присутствует на складе;
        - магазин принимает заказы.
        """

        return (
            self.is_active
            and self.quantity > 0
            and self.shop.state
        )

    def has_enough_quantity(self, requested_quantity):
        """
        Проверяет наличие требуемого количества товара.
        """

        if (
            not isinstance(requested_quantity, int)
            or isinstance(requested_quantity, bool)
            or requested_quantity <= 0
        ):
            return False

        return (
            self.is_available
            and self.quantity >= requested_quantity
        )


class Parameter(models.Model):
    """
    Справочник характеристик товаров.

    Позволяет создавать новые характеристики
    без изменения структуры базы данных.
    """

    name = models.CharField(
        max_length=255,
        verbose_name="Название характеристики",
        unique=True,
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
        verbose_name = "Характеристика"
        verbose_name_plural = "Характеристики"

        ordering = (
            "name",
            "id",
        )

    def __str__(self):
        """Строковое представление характеристики."""

        return self.name


class ProductParameter(models.Model):
    """
    Значение характеристики предложения поставщика.

    Связывает предложение товара с характеристикой
    и хранит её конкретное значение.
    """

    product_info = models.ForeignKey(
        ProductInfo,
        on_delete=models.CASCADE,
        related_name="parameters",
        verbose_name="Предложение поставщика",
    )

    parameter = models.ForeignKey(
        Parameter,
        on_delete=models.PROTECT,
        related_name="product_values",
        verbose_name="Характеристика",
    )

    value = models.TextField(
        verbose_name="Значение характеристики",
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
        verbose_name = "Значение характеристики"
        verbose_name_plural = "Значения характеристик"

        ordering = (
            "id",
        )

        constraints = [
            models.UniqueConstraint(
                fields=["product_info", "parameter"],
                name="unique_product_info_parameter",
            ),
        ]

    def __str__(self):
        """Строковое представление значения характеристики."""

        return f"{self.parameter.name}: {self.value}"