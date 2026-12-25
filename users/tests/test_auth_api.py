from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import reverse
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

User = get_user_model()


class UserAuthAPITests(APITestCase):
    def setUp(self):
        self.register = reverse("users_api:register")
        self.login = reverse("users_api:login")
        self.logout = reverse("users_api:logout")
        self.me = reverse("users_api:me")
        self.payload = {
            "email": "Buyer@EXAMPLE.COM", "first_name": "Иван", "last_name": "Иванов",
            "password": "B7!River-Stone_930", "password_confirm": "B7!River-Stone_930",
        }
        self.credentials = {"email": "buyer@example.com", "password": self.payload["password"]}

    def post_register(self, **changes):
        return self.client.post(self.register, {**self.payload, **changes}, format="json")

    def active_user(self):
        return User.objects.create_user(**self.credentials, first_name="Иван",
                                        last_name="Иванов", is_active=True)

    def sign_in(self):
        user = self.active_user()
        response = self.client.post(self.login, {**self.credentials, "email": "BUYER@example.com"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.client.credentials(HTTP_AUTHORIZATION="Token " + response.data["token"])
        return user

    def test_registration(self):
        response = self.post_register()
        self.assertEqual(response.status_code, 201, response.data)
        user = User.objects.get(pk=response.data["id"])
        self.assertEqual(user.type, User.Type.BUYER)
        self.assertFalse(user.is_active or user.is_staff or user.is_superuser)
        self.assertTrue(user.check_password(self.payload["password"]))
        self.assertFalse({"password", "password_confirm", "token"}.intersection(response.data))
        self.assertFalse(Token.objects.filter(user=user).exists())

    def test_duplicate_email(self):
        self.assertEqual(self.post_register().status_code, 201)
        response = self.post_register(email="buyer@example.com")
        self.assertEqual(response.status_code, 400)
        self.assertIn("email", response.data)
        self.assertEqual(User.objects.count(), 1)

    def test_password_mismatch(self):
        self.assertEqual(self.post_register(password_confirm="other").status_code, 400)
        self.assertFalse(User.objects.exists())

    @override_settings(AUTH_PASSWORD_VALIDATORS=[{
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 10},
    }])
    def test_password_validator(self):
        response = self.post_register(password="short", password_confirm="short")
        self.assertEqual(response.status_code, 400)
        self.assertIn("password", response.data)

    def test_registration_rejects_extra_fields(self):
        for field in ("is_active", "is_staff", "is_superuser", "type", "groups"):
            with self.subTest(field=field):
                response = self.post_register(**{field: "shop" if field == "type" else True})
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.data)
        self.assertFalse(User.objects.exists())

    def test_inactive_login(self):
        self.assertEqual(self.post_register().status_code, 201)
        self.assertEqual(self.client.post(self.login, self.credentials, format="json").status_code, 400)
        self.assertFalse(Token.objects.exists())

    def test_wrong_password(self):
        self.active_user()
        data = {**self.credentials, "password": "not-the-password"}
        self.assertEqual(self.client.post(self.login, data, format="json").status_code, 400)
        self.assertFalse(Token.objects.exists())

    def test_anonymous(self):
        self.assertEqual(self.client.get(self.me).status_code, 401)
        self.assertEqual(self.client.post(self.logout).status_code, 401)

    def test_profile(self):
        user = self.sign_in()
        other = User.objects.create_user(email="other@example.com", first_name="Олег", last_name="Орлов")
        response = self.client.get(self.me, {"id": other.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], user.pk)
        self.assertNotIn("password", response.data)
        self.assertEqual(self.client.patch(self.me, {"company": "Пример"}, format="json").status_code, 200)
        user.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual(user.company, "Пример")
        self.assertEqual(other.company, "")
        self.assertEqual(self.client.put(self.me, {}, format="json").status_code, 405)

    def test_profile_read_only_fields(self):
        self.sign_in()
        for field in ("id", "email", "type", "password", "is_staff", "is_active", "is_superuser"):
            with self.subTest(field=field):
                response = self.client.patch(self.me, {field: "new"}, format="json")
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.data)

    def test_logout(self):
        user = self.sign_in()
        self.assertEqual(self.client.post(self.logout).status_code, 204)
        self.assertFalse(Token.objects.filter(user=user).exists())
        self.assertEqual(self.client.get(self.me).status_code, 401)
