from django.test import TestCase
from django.utils import timezone

from users.models import ConfirmEmailToken, Contact, User


class DeliveryAndConfirmationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            email="owner@example.com", first_name="Иван", last_name="Петров",
        )

    def test_multiple_contacts_with_separate_recipient(self):
        for house in ("12А", "14"):
            contact = Contact(
                user=self.user, first_name="Анна", last_name="Орлова",
                email="recipient@example.com", phone="+79990000000",
                city="Тула", street="Садовая", house=house,
            )
            contact.full_clean()
            contact.save()
        self.assertEqual(self.user.contacts.count(), 2)
        self.assertEqual(self.user.contacts.first().email, "recipient@example.com")

    def test_confirmation_is_single_use(self):
        key = ConfirmEmailToken.issue(self.user)
        token = ConfirmEmailToken.objects.get(user=self.user)
        self.assertNotEqual(token.key_hash, key)
        self.assertTrue(ConfirmEmailToken.confirm(key))
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)
        self.assertFalse(ConfirmEmailToken.confirm(key))
        self.assertFalse(ConfirmEmailToken.objects.filter(user=self.user).exists())

    def test_reissue_replaces_previous_key(self):
        old = ConfirmEmailToken.issue(self.user)
        new = ConfirmEmailToken.issue(self.user)
        self.assertFalse(ConfirmEmailToken.confirm(old))
        self.assertTrue(ConfirmEmailToken.confirm(new))

    def test_expired_key_is_rejected(self):
        key = ConfirmEmailToken.issue(self.user)
        ConfirmEmailToken.objects.filter(user=self.user).update(
            created_at=timezone.now() - ConfirmEmailToken.LIFETIME,
        )
        self.assertFalse(ConfirmEmailToken.confirm(key))
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)

    def test_changed_address_is_not_confirmed(self):
        key = ConfirmEmailToken.issue(self.user)
        self.user.email = "new@example.com"
        self.user.save(update_fields=["email"])
        self.assertFalse(ConfirmEmailToken.confirm(key))
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)
