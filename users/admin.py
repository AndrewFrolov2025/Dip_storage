from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .forms import UserAdminChangeForm, UserAdminCreationForm
from .models import User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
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

    @staticmethod
    def _can_manage_users(request):
        """
        Проверяет право управления учётными записями пользователей.
        """
        return (
            request.user.is_active
            and request.user.is_staff
            and request.user.is_superuser
        )

    def has_module_permission(self, request):
        """
        Ограничивает доступ к разделу пользователей.
        """
        return self._can_manage_users(request)

    def has_view_permission(self, request, obj=None):
        """
        Ограничивает просмотр пользователей.
        """
        return self._can_manage_users(request)

    def has_add_permission(self, request):
        """
        Ограничивает создание пользователей.
        """
        return self._can_manage_users(request)

    def has_change_permission(self, request, obj=None):
        """
        Ограничивает изменение пользователей.
        """
        return self._can_manage_users(request)

    def has_delete_permission(self, request, obj=None):
        """
        Ограничивает удаление пользователей.
        """
        return self._can_manage_users(request)