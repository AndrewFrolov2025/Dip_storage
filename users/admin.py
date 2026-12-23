from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .admin_mixins import SuperuserOnlyAdminMixin
from .forms import UserAdminChangeForm, UserAdminCreationForm
from .models import Contact, User


@admin.register(User)
class UserAdmin(SuperuserOnlyAdminMixin, BaseUserAdmin):
    """
    Административная панель пользователей.

    Управляет учётными записями покупателей и поставщиков.
    Использует электронную почту вместо имени пользователя.

    Управление пользователями доступно только активным
    суперпользователям с доступом в административную панель.
    """

    form = UserAdminChangeForm
    add_form = UserAdminCreationForm

    list_display = (
        "email",
        "last_name",
        "first_name",
        "company",
        "type",
        "is_active",
        "is_staff",
        "is_superuser",
    )

    list_display_links = (
        "email",
    )

    list_filter = (
        "type",
        "is_active",
        "is_staff",
        "is_superuser",
        "groups",
    )

    search_fields = (
        "email",
        "first_name",
        "last_name",
        "middle_name",
        "company",
        "position",
    )

    ordering = (
        "email",
    )

    readonly_fields = (
        "last_login",
        "date_joined",
    )

    filter_horizontal = (
        "groups",
        "user_permissions",
    )

    list_per_page = 25

    fieldsets = (
        (
            "Учётная запись",
            {
                "fields": (
                    "email",
                    "password",
                ),
            },
        ),
        (
            "Персональные данные",
            {
                "fields": (
                    "last_name",
                    "first_name",
                    "middle_name",
                ),
            },
        ),
        (
            "Сведения о компании",
            {
                "fields": (
                    "company",
                    "position",
                ),
            },
        ),
        (
            "Тип пользователя",
            {
                "fields": (
                    "type",
                ),
            },
        ),
        (
            "Статус и права доступа",
            {
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                ),
            },
        ),
        (
            "Служебная информация",
            {
                "fields": (
                    "last_login",
                    "date_joined",
                ),
            },
        ),
    )

    add_fieldsets = (
        (
            "Учётная запись",
            {
                "classes": ("wide",),
                "fields": (
                    "email",
                    "password1",
                    "password2",
                ),
            },
        ),
        (
            "Персональные данные",
            {
                "fields": (
                    "last_name",
                    "first_name",
                    "middle_name",
                ),
            },
        ),
        (
            "Сведения о компании",
            {
                "fields": (
                    "company",
                    "position",
                ),
            },
        ),
        (
            "Тип и статус пользователя",
            {
                "fields": (
                    "type",
                    "is_active",
                ),
            },
        ),
    )


@admin.register(Contact)
class ContactAdmin(SuperuserOnlyAdminMixin, admin.ModelAdmin):
    """
    Административная панель контактных данных.

    Обеспечивает просмотр и управление адресами доставки
    и контактными данными получателей заказов.

    Управление контактами доступно только активным
    суперпользователям с доступом в административную панель.
    """

    list_display = (
        "id",
        "user",
        "recipient_name",
        "phone",
        "city",
        "street",
        "house",
    )

    list_display_links = (
        "id",
        "recipient_name",
    )

    list_filter = (
        "city",
    )

    search_fields = (
        "user__email",
        "email",
        "last_name",
        "first_name",
        "middle_name",
        "phone",
        "city",
        "street",
    )

    search_help_text = (
        "Поиск по электронной почте пользователя или получателя, "
        "ФИО, телефону, городу и улице."
    )

    ordering = (
        "-pk",
    )

    list_select_related = (
        "user",
    )

    autocomplete_fields = (
        "user",
    )

    list_per_page = 25

    fieldsets = (
        (
            "Владелец контактных данных",
            {
                "fields": (
                    "user",
                ),
            },
        ),
        (
            "Получатель заказа",
            {
                "fields": (
                    "last_name",
                    "first_name",
                    "middle_name",
                ),
            },
        ),
        (
            "Контактная информация",
            {
                "fields": (
                    "email",
                    "phone",
                ),
            },
        ),
        (
            "Адрес доставки",
            {
                "fields": (
                    "city",
                    "street",
                    "house",
                    "structure",
                    "building",
                    "apartment",
                ),
            },
        ),
    )

    @admin.display(
        description="Получатель",
        ordering="last_name",
    )
    def recipient_name(self, obj):
        """
        Возвращает полное имя получателя заказа.
        """
        return " ".join(
            part
            for part in (
                obj.last_name,
                obj.first_name,
                obj.middle_name,
            )
            if part
        )

    def get_readonly_fields(self, request, obj=None):
        """
        Запрещает изменение владельца существующего контакта.

        При создании контакта владелец выбирается
        администратором.
        """
        if obj is not None:
            return ("user",)

        return ()