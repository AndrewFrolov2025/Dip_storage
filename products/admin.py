from django.contrib import admin, messages
from django.db.models import Count
from django.utils import timezone

from .models import Category, Parameter, Product, ProductInfo, ProductParameter, Shop, ShopCategory


class ShopCategoryInline(admin.TabularInline):
    """Категории магазина."""

    model = ShopCategory
    extra = 0

    fields = (
        "category",
        "external_id",
        "created_at",
    )

    readonly_fields = (
        "created_at",
    )

    autocomplete_fields = (
        "category",
    )

    verbose_name = "Категория"
    verbose_name_plural = "Категории магазина"


class CategoryShopInline(admin.TabularInline):
    """Магазины категории."""

    model = ShopCategory
    extra = 0

    fields = (
        "shop",
        "external_id",
        "created_at",
    )

    readonly_fields = (
        "created_at",
    )

    autocomplete_fields = (
        "shop",
    )

    verbose_name = "Магазин"
    verbose_name_plural = "Магазины категории"


@admin.register(Shop)
class ShopAdmin(admin.ModelAdmin):
    """Управление магазинами поставщиков."""

    list_display = (
        "id",
        "name",
        "user",
        "state",
        "categories_count",
        "created_at",
        "updated_at",
    )

    list_display_links = (
        "id",
        "name",
    )

    list_filter = (
        "state",
        "created_at",
        "updated_at",
    )

    list_editable = (
        "state",
    )

    search_fields = (
        "name",
        "user__email",
        "url",
    )

    readonly_fields = (
        "created_at",
        "updated_at",
    )

    raw_id_fields = (
        "user",
    )

    ordering = (
        "name",
        "id",
    )

    list_per_page = 25

    save_on_top = True

    date_hierarchy = "created_at"

    inlines = (
        ShopCategoryInline,
    )

    actions = (
        "enable_orders",
        "disable_orders",
    )

    fieldsets = (
        (
            "Основная информация",
            {
                "fields": (
                    "name",
                    "user",
                    "url",
                ),
            },
        ),
        (
            "Управление заказами",
            {
                "fields": (
                    "state",
                ),
            },
        ),
        (
            "Служебная информация",
            {
                "fields": (
                    "created_at",
                    "updated_at",
                ),
                "classes": ("collapse",),
            },
        ),
    )

    def get_queryset(self, request):
        """Получение магазинов с количеством категорий."""

        queryset = super().get_queryset(request)

        return queryset.select_related(
            "user"
        ).annotate(
            category_total=Count(
                "shop_categories",
                distinct=True,
            )
        )

    @admin.display(
        description="Категорий",
        ordering="category_total",
    )
    def categories_count(self, obj):
        """Количество категорий магазина."""

        return obj.category_total

    @admin.action(
        description="Включить приём заказов",
        permissions=["change"],
    )
    def enable_orders(self, request, queryset):
        """Массовое включение приёма заказов."""

        updated = queryset.filter(
            state=False
        ).update(
            state=True,
            updated_at=timezone.now(),
        )

        self.message_user(
            request,
            f"Приём заказов включён. Магазинов: {updated}.",
            level=messages.SUCCESS,
        )

    @admin.action(
        description="Отключить приём заказов",
        permissions=["change"],
    )
    def disable_orders(self, request, queryset):
        """Массовое отключение приёма заказов."""

        updated = queryset.filter(
            state=True
        ).update(
            state=False,
            updated_at=timezone.now(),
        )

        self.message_user(
            request,
            f"Приём заказов отключён. Магазинов: {updated}.",
            level=messages.SUCCESS,
        )


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    """Управление категориями товаров."""

    list_display = (
        "id",
        "name",
        "shops_count",
        "created_at",
        "updated_at",
    )

    list_display_links = (
        "id",
        "name",
    )

    search_fields = (
        "name",
    )

    list_filter = (
        "created_at",
        "updated_at",
    )

    readonly_fields = (
        "created_at",
        "updated_at",
    )

    ordering = (
        "name",
        "id",
    )

    list_per_page = 25

    save_on_top = True

    inlines = (
        CategoryShopInline,
    )

    fieldsets = (
        (
            "Основная информация",
            {
                "fields": (
                    "name",
                ),
            },
        ),
        (
            "Служебная информация",
            {
                "fields": (
                    "created_at",
                    "updated_at",
                ),
                "classes": ("collapse",),
            },
        ),
    )

    def get_queryset(self, request):
        """Получение категорий с количеством магазинов."""

        queryset = super().get_queryset(request)

        return queryset.annotate(
            shop_total=Count(
                "shop_categories",
                distinct=True,
            )
        )

    @admin.display(
        description="Магазинов",
        ordering="shop_total",
    )
    def shops_count(self, obj):
        """Количество магазинов категории."""

        return obj.shop_total


class ProductParameterInline(admin.TabularInline):
    """
    Встроенное управление характеристиками
    предложения поставщика.
    """

    model = ProductParameter

    extra = 0

    autocomplete_fields = (
        "parameter",
    )

    fields = (
        "parameter",
        "value",
    )

    verbose_name = "Характеристика"
    verbose_name_plural = "Характеристики товара"

    show_change_link = True

    def get_queryset(self, request):
        """Оптимизация загрузки характеристик."""

        queryset = super().get_queryset(request)

        return queryset.select_related(
            "parameter",
        )


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    """Управление общим каталогом товаров."""

    list_display = (
        "id",
        "name",
        "category",
        "offers_count",
        "created_at",
        "updated_at",
    )

    list_display_links = (
        "id",
        "name",
    )

    list_filter = (
        "category",
        "created_at",
        "updated_at",
    )

    search_fields = (
        "name",
        "description",
        "category__name",
    )

    autocomplete_fields = (
        "category",
    )

    readonly_fields = (
        "created_at",
        "updated_at",
    )

    ordering = (
        "name",
        "id",
    )

    list_per_page = 25

    save_on_top = True

    fieldsets = (
        (
            "Основная информация",
            {
                "fields": (
                    "name",
                    "category",
                    "description",
                ),
            },
        ),
        (
            "Служебная информация",
            {
                "fields": (
                    "created_at",
                    "updated_at",
                ),
                "classes": ("collapse",),
            },
        ),
    )

    def get_queryset(self, request):
        """Получение товаров с количеством предложений."""

        queryset = super().get_queryset(request)

        return queryset.select_related(
            "category",
        ).annotate(
            offer_total=Count(
                "offers",
                distinct=True,
            ),
        )

    @admin.display(
        description="Предложений",
        ordering="offer_total",
    )
    def offers_count(self, obj):
        """Количество предложений поставщиков."""

        return obj.offer_total


@admin.register(ProductInfo)
class ProductInfoAdmin(admin.ModelAdmin):
    """
    Управление предложениями поставщиков,
    ценами и складскими остатками.
    """

    list_display = (
        "id",
        "product",
        "shop",
        "external_id",
        "model",
        "price",
        "price_rrc",
        "quantity",
        "is_active",
        "availability",
        "updated_at",
    )

    list_display_links = (
        "id",
        "product",
    )

    list_editable = (
        "price",
        "quantity",
        "is_active",
    )

    list_filter = (
        "is_active",
        "shop",
        "shop__state",
        "product__category",
        "created_at",
        "updated_at",
    )

    search_fields = (
        "product__name",
        "shop__name",
        "model",
        "=external_id",
    )

    autocomplete_fields = (
        "product",
        "shop",
    )

    readonly_fields = (
        "availability",
        "created_at",
        "updated_at",
    )

    ordering = (
        "id",
    )

    list_per_page = 25

    save_on_top = True

    inlines = (
        ProductParameterInline,
    )

    actions = (
        "activate_offers",
        "deactivate_offers",
        "reset_quantity",
    )

    fieldsets = (
        (
            "Основная информация",
            {
                "fields": (
                    "product",
                    "shop",
                    "external_id",
                    "model",
                ),
            },
        ),
        (
            "Стоимость",
            {
                "fields": (
                    "price",
                    "price_rrc",
                ),
            },
        ),
        (
            "Склад",
            {
                "fields": (
                    "quantity",
                    "is_active",
                    "availability",
                ),
            },
        ),
        (
            "Служебная информация",
            {
                "fields": (
                    "created_at",
                    "updated_at",
                ),
                "classes": ("collapse",),
            },
        ),
    )

    def get_queryset(self, request):
        """Оптимизация загрузки предложений."""

        queryset = super().get_queryset(request)

        return queryset.select_related(
            "product",
            "product__category",
            "shop",
        )

    @admin.display(
        boolean=True,
        description="Доступен для заказа",
    )
    def availability(self, obj):
        """Отображение доступности предложения."""

        if obj is None or not obj.pk:
            return None

        return obj.is_available

    @admin.action(
        description="Активировать предложения",
        permissions=["change"],
    )
    def activate_offers(self, request, queryset):
        """Массовая активация предложений."""

        updated = queryset.filter(
            is_active=False,
        ).update(
            is_active=True,
            updated_at=timezone.now(),
        )

        self.message_user(
            request,
            f"Активировано предложений: {updated}.",
            level=messages.SUCCESS,
        )

    @admin.action(
        description="Деактивировать предложения",
        permissions=["change"],
    )
    def deactivate_offers(self, request, queryset):
        """Массовая деактивация предложений."""

        updated = queryset.filter(
            is_active=True,
        ).update(
            is_active=False,
            updated_at=timezone.now(),
        )

        self.message_user(
            request,
            f"Деактивировано предложений: {updated}.",
            level=messages.SUCCESS,
        )

    @admin.action(
        description="Обнулить складские остатки",
        permissions=["change"],
    )
    def reset_quantity(self, request, queryset):
        """Массовое обнуление складских остатков."""

        updated = queryset.filter(
            quantity__gt=0,
        ).update(
            quantity=0,
            updated_at=timezone.now(),
        )

        self.message_user(
            request,
            f"Обнулены остатки предложений: {updated}.",
            level=messages.SUCCESS,
        )

@admin.register(Parameter)
class ParameterAdmin(admin.ModelAdmin):
    """Управление справочником характеристик."""

    list_display = (
        "id",
        "name",
        "usage_count",
        "created_at",
        "updated_at",
    )

    list_display_links = (
        "id",
        "name",
    )

    search_fields = (
        "name",
    )

    list_filter = (
        "created_at",
        "updated_at",
    )

    readonly_fields = (
        "created_at",
        "updated_at",
    )

    ordering = (
        "name",
        "id",
    )

    list_per_page = 25

    save_on_top = True

    fieldsets = (
        (
            "Основная информация",
            {
                "fields": (
                    "name",
                ),
            },
        ),
        (
            "Служебная информация",
            {
                "fields": (
                    "created_at",
                    "updated_at",
                ),
                "classes": ("collapse",),
            },
        ),
    )

    def get_queryset(self, request):
        """Получение количества использований характеристики."""

        queryset = super().get_queryset(request)

        return queryset.annotate(
            value_total=Count(
                "product_values",
                distinct=True,
            ),
        )

    @admin.display(
        description="Использований",
        ordering="value_total",
    )
    def usage_count(self, obj):
        """Количество использований характеристики."""

        return obj.value_total

@admin.register(ProductParameter)
class ProductParameterAdmin(admin.ModelAdmin):
    """Управление значениями характеристик товаров."""

    list_display = (
        "id",
        "product_name",
        "shop_name",
        "parameter",
        "value",
        "updated_at",
    )

    list_display_links = (
        "id",
        "product_name",
    )

    list_filter = (
        "parameter",
        "product_info__shop",
        "created_at",
        "updated_at",
    )

    search_fields = (
        "product_info__product__name",
        "product_info__shop__name",
        "parameter__name",
        "value",
    )

    autocomplete_fields = (
        "product_info",
        "parameter",
    )

    readonly_fields = (
        "created_at",
        "updated_at",
    )

    ordering = (
        "id",
    )

    list_per_page = 25

    save_on_top = True

    fieldsets = (
        (
            "Основная информация",
            {
                "fields": (
                    "product_info",
                    "parameter",
                    "value",
                ),
            },
        ),
        (
            "Служебная информация",
            {
                "fields": (
                    "created_at",
                    "updated_at",
                ),
                "classes": ("collapse",),
            },
        ),
    )

    def get_queryset(self, request):
        """Оптимизация загрузки связанных объектов."""

        queryset = super().get_queryset(request)

        return queryset.select_related(
            "product_info",
            "product_info__product",
            "product_info__shop",
            "parameter",
        )

    @admin.display(
        description="Товар",
        ordering="product_info__product__name",
    )
    def product_name(self, obj):
        """Наименование товара."""

        return obj.product_info.product.name

    @admin.display(
        description="Магазин",
        ordering="product_info__shop__name",
    )
    def shop_name(self, obj):
        """Наименование магазина."""

        return obj.product_info.shop.name