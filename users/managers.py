from django.contrib.auth.base_user import BaseUserManager
from django.db.models import Value
from django.db.models.functions import Lower


class UserManager(BaseUserManager):
    """
    Менеджер пользователей с авторизацией по электронной почте.

    Обеспечивает создание пользователей и суперпользователей,
    а также регистронезависимый поиск по электронной почте.
    """

    use_in_migrations = True

    def _get_by_email_queryset(self, email):
        """
        Формирует запрос для регистронезависимого поиска
        пользователя по адресу электронной почты.
        """
        return self.alias(
            email_lower=Lower("email"),
        ).filter(
            email_lower=Lower(Value(email.strip())),
        )

    def get_by_natural_key(self, username):
        """
        Возвращает пользователя по адресу электронной почты
        без учёта регистра.
        """
        return self._get_by_email_queryset(username).get()

    async def aget_by_natural_key(self, username):
        """
        Асинхронно возвращает пользователя по адресу
        электронной почты без учёта регистра.
        """
        return await self._get_by_email_queryset(username).aget()

    def _create_user(self, email, password, **extra_fields):
        """
        Создаёт и сохраняет пользователя с указанным email и паролем.
        """
        if not email or not email.strip():
            raise ValueError(
                "Необходимо указать адрес электронной почты."
            )

        email = self.normalize_email(email.strip())

        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)

        return user

    def create_user(self, email, password=None, **extra_fields):
        """
        Создаёт обычного пользователя.
        """
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)

        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        """
        Создаёт суперпользователя с административными правами.
        """
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)

        if extra_fields.get("is_staff") is not True:
            raise ValueError(
                "Суперпользователь должен иметь is_staff=True."
            )

        if extra_fields.get("is_superuser") is not True:
            raise ValueError(
                "Суперпользователь должен иметь is_superuser=True."
            )

        if extra_fields.get("is_active") is not True:
            raise ValueError(
                "Суперпользователь должен иметь is_active=True."
            )

        return self._create_user(email, password, **extra_fields)