from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Value
from django.db.models.functions import Lower

User = get_user_model()


class EmailAlreadyUsed(Exception):
    pass


def email_exists(email):
    return User.objects.alias(key=Lower("email")).filter(
        key=Lower(Value(email))
    ).exists()


def register_buyer(*, email, password, first_name, last_name,
                   middle_name="", company="", position=""):
    email = User.objects.normalize_email(email.strip())
    if email_exists(email):
        raise EmailAlreadyUsed
    try:
        with transaction.atomic():
            return User.objects.create_user(
                email=email, password=password, first_name=first_name,
                last_name=last_name, middle_name=middle_name,
                company=company, position=position, type=User.Type.BUYER,
                is_active=False, is_staff=False, is_superuser=False,
            )
    except IntegrityError as exc:
        # Повторная проверка вне savepoint на случай параллельной регистрации.
        if email_exists(email):
            raise EmailAlreadyUsed from exc
        raise
