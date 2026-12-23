from django.conf import settings
from django.db import models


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