from django.contrib.auth import get_user_model

from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient, APITestCase


User = get_user_model()


class AuthenticationIntegrationTests(APITestCase):
    """
    Интеграционные тесты токенной аутентификации
    и взаимодействия API пользователей и заказов.
    """

    LOGIN_URL = "/api/v1/users/login/"
    LOGOUT_URL = "/api/v1/users/logout/"
    PROFILE_URL = "/api/v1/users/me/"

    BASKET_URL = "/api/v1/basket/"
    ORDERS_URL = "/api/v1/orders/"
    SUPPLIER_ORDERS_URL = "/api/v1/supplier/orders/"

    PASSWORD = "TestPassword_2026!Strong"

    @classmethod
    def setUpTestData(cls):
        cls.buyer = User.objects.create_user(
            email="integration-buyer@example.com",
            password=cls.PASSWORD,
            first_name="Иван",
            last_name="Покупатель",
            type="buyer",
            is_active=True,
        )

        cls.supplier = User.objects.create_user(
            email="integration-supplier@example.com",
            password=cls.PASSWORD,
            first_name="Пётр",
            last_name="Поставщик",
            type="shop",
            is_active=True,
        )

    def authenticate_with_token(self, user):
        """
        Авторизует клиента через настоящий DRF-токен.
        Не использует force_authenticate.
        """
        token, _ = Token.objects.get_or_create(user=user)

        self.client.credentials(
            HTTP_AUTHORIZATION=f"Token {token.key}"
        )

        return token

    def test_buyer_can_access_profile_with_token(self):
        """Покупатель получает собственный профиль по токену."""
        self.authenticate_with_token(self.buyer)

        response = self.client.get(self.PROFILE_URL)

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertEqual(
            response.data["email"],
            self.buyer.email,
        )

    def test_buyer_can_access_basket_with_token(self):
        """Покупатель получает корзину по токену."""
        self.authenticate_with_token(self.buyer)

        response = self.client.get(self.BASKET_URL)

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

    def test_buyer_can_access_orders_with_token(self):
        """Покупатель получает список заказов по токену."""
        self.authenticate_with_token(self.buyer)

        response = self.client.get(self.ORDERS_URL)

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

    def test_buyer_cannot_access_supplier_orders(self):
        """Покупатель не имеет доступа к заказам поставщика."""
        self.authenticate_with_token(self.buyer)

        response = self.client.get(self.SUPPLIER_ORDERS_URL)

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_supplier_cannot_access_buyer_basket(self):
        """Поставщик не имеет доступа к корзине покупателя."""
        self.authenticate_with_token(self.supplier)

        response = self.client.get(self.BASKET_URL)

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_anonymous_user_cannot_access_basket(self):
        """Неавторизованный пользователь не получает корзину."""
        response = self.client.get(self.BASKET_URL)

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_anonymous_user_cannot_access_orders(self):
        """Неавторизованный пользователь не получает заказы."""
        response = self.client.get(self.ORDERS_URL)

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_revoked_token_cannot_access_orders(self):
        """После выхода старый токен не даёт доступа к заказам."""
        token = self.authenticate_with_token(self.buyer)

        logout_response = self.client.post(self.LOGOUT_URL)

        self.assertEqual(
            logout_response.status_code,
            status.HTTP_204_NO_CONTENT,
        )

        self.assertFalse(
            Token.objects.filter(key=token.key).exists()
        )

        response = self.client.get(self.ORDERS_URL)

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_revoked_token_cannot_access_basket(self):
        """После выхода старый токен не даёт доступа к корзине."""
        token = self.authenticate_with_token(self.buyer)

        logout_response = self.client.post(self.LOGOUT_URL)

        self.assertEqual(
            logout_response.status_code,
            status.HTTP_204_NO_CONTENT,
        )

        self.assertFalse(
            Token.objects.filter(key=token.key).exists()
        )

        response = self.client.get(self.BASKET_URL)

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_complete_authentication_lifecycle(self):
        """
        Полный цикл работы клиента:
        вход, получение токена, профиль, корзина,
        заказы, выход и повторный запрос.
        """

        # 1. Вход через API.
        login_response = self.client.post(
            self.LOGIN_URL,
            {
                "email": self.buyer.email,
                "password": self.PASSWORD,
            },
            format="json",
        )

        self.assertEqual(
            login_response.status_code,
            status.HTTP_200_OK,
        )

        # 2. Проверяем создание токена.
        token = Token.objects.get(user=self.buyer)

        self.assertIn(
            token.key,
            login_response.data.values(),
            "API входа не вернул созданный токен.",
        )

        # 3. Используем отдельный HTTP-клиент без сессии.
        api_client = APIClient()

        api_client.credentials(
            HTTP_AUTHORIZATION=f"Token {token.key}"
        )

        # 4. Получаем профиль.
        profile_response = api_client.get(self.PROFILE_URL)

        self.assertEqual(
            profile_response.status_code,
            status.HTTP_200_OK,
        )

        self.assertEqual(
            profile_response.data["email"],
            self.buyer.email,
        )

        # 5. Получаем корзину.
        basket_response = api_client.get(self.BASKET_URL)

        self.assertEqual(
            basket_response.status_code,
            status.HTTP_200_OK,
        )

        # 6. Получаем заказы.
        orders_response = api_client.get(self.ORDERS_URL)

        self.assertEqual(
            orders_response.status_code,
            status.HTTP_200_OK,
        )

        # 7. Выполняем выход.
        logout_response = api_client.post(self.LOGOUT_URL)

        self.assertEqual(
            logout_response.status_code,
            status.HTTP_204_NO_CONTENT,
        )

        # 8. Проверяем удаление токена.
        self.assertFalse(
            Token.objects.filter(user=self.buyer).exists()
        )

        # 9. Повторно используем прежний токен.
        revoked_response = api_client.get(self.PROFILE_URL)

        self.assertEqual(
            revoked_response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )