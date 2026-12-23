from django.contrib import admin, messages
from django.db.models import Count
from django.utils import timezone

from .models import Category, Shop, ShopCategory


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
