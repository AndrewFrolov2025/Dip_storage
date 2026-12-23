"""Создание и изменение учётных записей через формы администратора."""

from django.test import TestCase

from users.forms import UserAdminChangeForm, UserAdminCreationForm
from users.models import User


class AdminFormTests(TestCase):
    def setUp(self):
        self.profile = {
            "email": "anna@example.com",
            "first_name": "Анна",
            "last_name": "Орлова",
            "type": User.Type.SHOP,
            "company": "Маяк",
            "is_active": True,
        }
        self.data = dict(self.profile, password1="Lake!8-Orange-Z3", password2="Lake!8-Orange-Z3")

    def test_creation_hashes_password_and_ignores_extra_privileges(self):
        form = UserAdminCreationForm(data=dict(self.data, is_staff=True, is_superuser=True))
        self.assertTrue(form.is_valid(), form.errors)
        user = form.save()
        user.refresh_from_db()
        self.assertTrue(user.check_password(self.data["password1"]))
        self.assertTrue(user.is_active)
        self.assertEqual(user.type, User.Type.SHOP)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_password_mismatch(self):
        form = UserAdminCreationForm(data=dict(self.data, password2="different"))
        self.assertFalse(form.is_valid())
        self.assertTrue(form.has_error("password2", "password_mismatch"))

    def test_duplicate_email_is_rejected_before_save(self):
        User.objects.create_user(**self.profile)
        for email in ("anna@example.com", "ANNA@example.com"):
            with self.subTest(email=email):
                form = UserAdminCreationForm(data=dict(self.data, email=email))
                self.assertFalse(form.is_valid())
                # LOWER(email) может дать ошибку всей формы, а не поля.
                self.assertTrue(form.has_error("email") or form.non_field_errors())

    def test_profile_change_preserves_password_hash(self):
        user = User.objects.create_user(password=self.data["password1"], **self.profile)
        old_hash = user.password
        form = UserAdminChangeForm(
            instance=user, data=dict(self.profile, company="Вектор", password="ignored")
        )
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        user.refresh_from_db()
        self.assertEqual(user.company, "Вектор")
        self.assertEqual(user.password, old_hash)
