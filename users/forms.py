from django.contrib.auth.forms import (
    BaseUserCreationForm,
    UserChangeForm,
)

from .models import User


class UserAdminCreationForm(BaseUserCreationForm):
    """
    Форма создания пользователя в административной панели.

    Использует электронную почту вместо имени пользователя.
    Обеспечивает проверку и хеширование пароля средствами Django.
    """

    class Meta:
        model = User
        fields = (
            "email",
            "first_name",
            "last_name",
            "middle_name",
            "company",
            "position",
            "type",
            "is_active",
        )


class UserAdminChangeForm(UserChangeForm):
    """
    Форма изменения пользователя в административной панели.

    Позволяет редактировать персональные данные, тип пользователя,
    статус учётной записи и административные разрешения.
    """

    class Meta:
        model = User
        fields = (
            "email",
            "password",
            "first_name",
            "last_name",
            "middle_name",
            "company",
            "position",
            "type",
            "is_active",
            "is_staff",
            "is_superuser",
            "groups",
            "user_permissions",
        )