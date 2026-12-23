from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models.functions import Lower
from django.utils.translation import gettext_lazy as _

from .managers import UserManager


class User(AbstractUser):
    """
    Пользователь сервиса автоматизации закупок.

    Для аутентификации используется адрес электронной почты.
    Поддерживаются два типа пользователей:
    покупатель и поставщик.
    """

    class Type(models.TextChoices):
        """
        Типы пользователей сервиса.
        """

        BUYER = "buyer", _("Покупатель")
        SHOP = "shop", _("Поставщик")

    username = None

    email = models.EmailField(
        verbose_name=_("Электронная почта"),
        max_length=254,
        unique=True,
    )

    first_name = models.CharField(
        verbose_name=_("Имя"),
        max_length=150,
    )

    last_name = models.CharField(
        verbose_name=_("Фамилия"),
        max_length=150,
    )

    middle_name = models.CharField(
        verbose_name=_("Отчество"),
        max_length=150,
        blank=True,
    )

    company = models.CharField(
        verbose_name=_("Компания"),
        max_length=255,
        blank=True,
    )

    position = models.CharField(
        verbose_name=_("Должность"),
        max_length=150,
        blank=True,
    )

    type = models.CharField(
        verbose_name=_("Тип пользователя"),
        max_length=10,
        choices=Type.choices,
        default=Type.BUYER,
    )

    is_active = models.BooleanField(
        verbose_name=_("Активен"),
        default=False,
        help_text=_(
            "Определяет, может ли пользователь авторизоваться "
            "в системе."
        ),
    )

    objects = UserManager()

    USERNAME_FIELD = "email"

    REQUIRED_FIELDS = [
        "first_name",
        "last_name",
    ]

    class Meta:
        verbose_name = _("Пользователь")
        verbose_name_plural = _("Пользователи")
        ordering = ["email"]

        constraints = [
            models.UniqueConstraint(
                Lower("email"),
                name="users_user_email_ci_unique",
            ),
        ]

    def __str__(self):
        """
        Возвращает строковое представление пользователя.
        """
        return self.email
