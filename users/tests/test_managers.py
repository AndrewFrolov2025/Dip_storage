"""Создание пользователей, поиск по email и вход в систему."""

from django.contrib.auth import authenticate
from django.test import TestCase

from users.models import User


PASSWORD = "Example-7!River-42"
NAMES = {"first_name": "Анна", "last_name": "Орлова"}


class UserManagerTests(TestCase):
    def test_create_user_normalizes_domain_and_hashes_password(self):
        user = User.objects.create_user("  AnNa@EXAMPLE.COM  ", PASSWORD, **NAMES)
        user.refresh_from_db()
        self.assertEqual(user.email, "AnNa@example.com")
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertNotEqual(user.password, PASSWORD)
        self.assertTrue(user.check_password(PASSWORD))

    def test_no_password_means_unusable_password(self):
        user = User.objects.create_user("guest@example.com", **NAMES)
        self.assertFalse(user.has_usable_password())

    def test_missing_email_is_rejected(self):
        for value in (None, "", "   "):
            with self.subTest(email=value), self.assertRaises(ValueError):
                User.objects.create_user(value, **NAMES)
        self.assertFalse(User.objects.exists())

    def test_create_superuser(self):
        user = User.objects.create_superuser("admin@example.com", PASSWORD, **NAMES)
        self.assertTrue(user.is_active)
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.check_password(PASSWORD))

    def test_superuser_requires_all_three_flags(self):
        for flag in ("is_active", "is_staff", "is_superuser"):
            with self.subTest(flag=flag), self.assertRaisesRegex(ValueError, flag):
                User.objects.create_superuser("admin@example.com", **NAMES, **{flag: False})
        self.assertFalse(User.objects.exists())


class EmailLoginTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            "Anna@example.com", PASSWORD, is_active=True, **NAMES
        )

    def test_login_ignores_case_and_outer_spaces(self):
        user = authenticate(email="  ANNA@Example.COM  ", password=PASSWORD)
        self.assertEqual(user, self.user)

    async def test_async_lookup_ignores_case_and_outer_spaces(self):
        user = await User.objects.aget_by_natural_key("  aNNa@EXAMPLE.COM  ")
        self.assertEqual(user, self.user)

    def test_unknown_email(self):
        with self.assertRaises(User.DoesNotExist):
            User.objects.get_by_natural_key("absent@example.com")

    def test_wrong_password_denied(self):
        self.assertIsNone(authenticate(email=self.user.email, password="wrong"))

    def test_inactive_user_denied(self):
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])
        self.assertIsNone(authenticate(email=self.user.email, password=PASSWORD))
