"""Доступ к управлению пользователями и работа страниц Django Admin."""

from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse

from users.forms import UserAdminChangeForm, UserAdminCreationForm
from users.models import User


class UserAdminTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        names = {"first_name": "Анна", "last_name": "Орлова"}
        cls.root = User.objects.create_superuser("root@example.com", **names)
        cls.shop = User.objects.create_user(
            "shop@example.com", type=User.Type.SHOP, company="Lighthouse",
            is_active=True, **names
        )
        cls.staff = User.objects.create_user(
            "staff@example.com", is_staff=True, is_active=True, **names
        )
        cls.urls = {
            "list": reverse("admin:users_user_changelist"),
            "add": reverse("admin:users_user_add"),
            "change": reverse("admin:users_user_change", args=[cls.shop.pk]),
            "delete": reverse("admin:users_user_delete", args=[cls.shop.pk]),
        }

    def test_superuser_can_open_all_pages(self):
        self.client.force_login(self.root)
        for page, url in self.urls.items():
            with self.subTest(page=page):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                if page == "add":
                    form = response.context["adminform"].form
                    self.assertIsInstance(form, UserAdminCreationForm)
                    self.assertNotIn("is_superuser", form.fields)
                elif page == "change":
                    form = response.context["adminform"].form
                    self.assertIsInstance(form, UserAdminChangeForm)
                    self.assertNotIn("last_login", form.fields)
                    self.assertNotIn("date_joined", form.fields)

    def test_anonymous_nonstaff_and_inactive_redirect_to_login(self):
        inactive = User.objects.create_user(
            "inactive@example.com", first_name="Иван", last_name="Ильин",
            is_staff=True, is_superuser=True, is_active=False
        )
        for user in (None, self.shop, inactive):
            self.client.logout()
            if user is not None:
                self.client.force_login(user)
            for page, url in self.urls.items():
                with self.subTest(user=user, page=page):
                    response = self.client.get(url)
                    self.assertRedirects(
                        response, f"{reverse('admin:login')}?next={url}",
                        fetch_redirect_response=False,
                    )

    def test_staff_denied_even_with_explicit_user_permissions(self):
        permissions = Permission.objects.filter(
            content_type__app_label="users", content_type__model="user"
        )
        self.staff.user_permissions.set(permissions)
        self.client.force_login(self.staff)
        self.assertNotContains(self.client.get(reverse("admin:index")), self.urls["list"])
        for page, url in self.urls.items():
            with self.subTest(page=page):
                self.assertEqual(self.client.get(url).status_code, 403)
        response = self.client.post(self.urls["delete"], {"post": "yes"})
        self.assertEqual(response.status_code, 403)
        self.assertTrue(User.objects.filter(pk=self.shop.pk).exists())

    def test_search_by_company_and_filter_by_role(self):
        self.client.force_login(self.root)
        for params in ({"q": "lighthouse"}, {"type__exact": "shop"}):
            with self.subTest(params=params):
                response = self.client.get(self.urls["list"], params)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(list(response.context["cl"].result_list), [self.shop])

    def test_list_is_sorted_by_email_and_paginated(self):
        self.client.force_login(self.root)
        User.objects.bulk_create([
            User(email=f"buyer{i:02d}@example.com", first_name="Иван", last_name="Ильин")
            for i in reversed(range(24))
        ])
        response = self.client.get(self.urls["list"])
        self.assertEqual(response.status_code, 200)
        changelist = response.context["cl"]
        self.assertIn("email", changelist.list_display)
        self.assertIn("type", changelist.list_display)
        self.assertEqual(changelist.paginator.num_pages, 2)
        expected = [f"buyer{i:02d}@example.com" for i in range(24)] + [self.root.email]
        self.assertEqual([u.email for u in changelist.result_list], expected)
