"""Валидация пользователя и уникальность email в БД."""

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from users.models import User


class UserModelTests(TestCase):
    def setUp(self):
        self.user = User(
            email="Anna@example.com", first_name="Анна", last_name="Орлова"
        )
        self.user.set_unusable_password()

    def test_minimal_profile_is_inactive_buyer(self):
        self.user.full_clean()
        self.assertEqual(self.user.type, User.Type.BUYER)
        self.assertFalse(self.user.is_active)
        self.assertEqual(str(self.user), self.user.email)

    def test_shop_profile_round_trip(self):
        self.user.type = User.Type.SHOP
        self.user.company = "Маяк"
        self.user.position = "Директор"
        self.user.middle_name = "Ивановна"
        self.user.full_clean()
        self.user.save()
        saved = User.objects.get(pk=self.user.pk)
        self.assertEqual(saved.type, User.Type.SHOP)
        self.assertEqual(saved.company, "Маяк")
        self.assertEqual(saved.position, "Директор")
        self.assertEqual(saved.middle_name, "Ивановна")

    def test_invalid_profile_fields(self):
        for field, value, code in (
            ("email", "", "blank"),
            ("first_name", "", "blank"),
            ("last_name", "", "blank"),
            ("email", "not-an-email", "invalid"),
            ("type", "unknown", "invalid_choice"),
        ):
            with self.subTest(field=field, value=value):
                original = getattr(self.user, field)
                setattr(self.user, field, value)
                with self.assertRaises(ValidationError) as caught:
                    self.user.full_clean()
                setattr(self.user, field, original)
                errors = caught.exception.error_dict[field]
                self.assertIn(code, [error.code for error in errors])

    def test_database_rejects_duplicate_email_even_with_different_case(self):
        self.user.save()
        for email in (self.user.email, "ANNA@EXAMPLE.COM"):
            with self.subTest(email=email):
                # Отдельная точка сохранения для каждого ожидаемого отказа БД.
                with self.assertRaises(IntegrityError), transaction.atomic():
                    User.objects.create(email=email, first_name="Иван", last_name="Ильин")
