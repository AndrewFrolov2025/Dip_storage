import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models, transaction
from django.db.models.functions import Lower
from django.utils import timezone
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


class Contact(models.Model):
    """Получатель и адрес доставки из адресной книги пользователя."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="contacts",
        verbose_name=_("Пользователь"),
    )
    last_name = models.CharField(_("Фамилия"), max_length=150)
    first_name = models.CharField(_("Имя"), max_length=150)
    middle_name = models.CharField(_("Отчество"), max_length=150, blank=True)
    email = models.EmailField(_("Электронная почта"))
    phone = models.CharField(_("Телефон"), max_length=20)
    city = models.CharField(_("Город"), max_length=100)
    street = models.CharField(_("Улица"), max_length=150)
    house = models.CharField(_("Дом"), max_length=15)
    structure = models.CharField(_("Корпус"), max_length=15, blank=True)
    building = models.CharField(_("Строение"), max_length=15, blank=True)
    apartment = models.CharField(_("Квартира"), max_length=15, blank=True)

    class Meta:
        verbose_name = _("Контакт для доставки")
        verbose_name_plural = _("Контакты для доставки")
        ordering = ["-pk"]

    def __str__(self):
        return f"{self.city}, {self.street}, {self.house}"


class ConfirmEmailToken(models.Model):
    """Одноразовое подтверждение почты при регистрации."""

    LIFETIME = timedelta(hours=24)

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="confirm_email_token",
        verbose_name=_("Пользователь"),
    )
    email = models.EmailField(_("Подтверждаемый адрес"), editable=False)
    key_hash = models.CharField(
        _("Хеш токена"), max_length=64, unique=True, editable=False,
    )
    created_at = models.DateTimeField(
        _("Время выдачи"), default=timezone.now, editable=False,
    )

    class Meta:
        verbose_name = _("Токен подтверждения почты")
        verbose_name_plural = _("Токены подтверждения почты")

    def __str__(self):
        return f"Подтверждение почты пользователя №{self.user_id}"

    @property
    def is_expired(self):
        return timezone.now() >= self.created_at + self.LIFETIME

    @staticmethod
    def _digest(key):
        return hashlib.sha256(key.encode("utf-8")).hexdigest()

    @classmethod
    @transaction.atomic
    def issue(cls, user):
        """Возвращает ключ для письма. Повторная выдача отменяет старый ключ."""
        owner = User.objects.select_for_update().get(pk=user.pk)
        if owner.is_active or owner.email != user.email:
            raise ValueError("Регистрация уже подтверждена или адрес изменён.")

        key = secrets.token_urlsafe(32)
        cls.objects.update_or_create(
            user=owner,
            defaults={
                "email": owner.email,
                "key_hash": cls._digest(key),
                "created_at": timezone.now(),
            },
        )
        return key

    @classmethod
    @transaction.atomic
    def confirm(cls, key):
        """Активирует учётную запись один раз. Не использует ключ для входа."""
        if not isinstance(key, str) or len(key) != 43 or not key.isascii():
            return False
        digest = cls._digest(key)
        user_id = cls.objects.filter(key_hash=digest).values_list(
            "user_id", flat=True,
        ).first()
        if user_id is None:
            return False

        # Как и при выдаче, сначала блокируем пользователя, затем токен.
        owner = User.objects.select_for_update().filter(pk=user_id).first()
        if owner is None:
            return False
        token = cls.objects.select_for_update().filter(
            user=owner, key_hash=digest,
        ).first()
        if token is None:
            return False
        valid = (
            not token.is_expired
            and not owner.is_active
            and owner.email == token.email
        )
        token.delete()
        if valid:
            owner.is_active = True
            owner.save(update_fields=["is_active"])
        return valid
