import tempfile
from datetime import timedelta

from django.core.cache import cache
from django.core.files.base import ContentFile
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from users.models import CustomUser, PendingRegistration

PASSWORD = "S3cure-pass-phrase"
DATA = {
    "email": "jane@example.com", "phone_number": "+380501234567",
    "first_name": "Jane", "last_name": "Doe",
}


class DeleteAccountTests(APITestCase):
    def setUp(self):
        cache.clear()  # throttling
        self.user = CustomUser.objects.create_user(password=PASSWORD, **DATA)
        self.refresh = RefreshToken.for_user(self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.refresh.access_token}")

    def delete(self, password=PASSWORD):
        return self.client.post(reverse("users:me-delete"), {"password": password}, format="json")

    def test_erases_personal_data_and_keeps_row(self):
        PendingRegistration.objects.create(
            **DATA, password="hash", terms_version="1", status="completed",
            user=self.user, expires_at=timezone.now() + timedelta(hours=1),
        )
        self.assertEqual(self.delete().status_code, 204)

        user = CustomUser.objects.get(pk=self.user.pk)
        self.assertFalse(user.is_active)
        self.assertFalse(user.has_usable_password())
        self.assertIsNone(user.phone_number)
        self.assertEqual(user.email, f"deleted-{user.pk}@deleted.invalid")
        self.assertEqual(user.get_full_name(), "Deleted user")
        self.assertFalse(PendingRegistration.objects.exists())

        # Email and phone number can be used again
        CustomUser.objects.create_user(password=PASSWORD, **DATA)

    def test_tokens_and_login_stop_working(self):
        self.delete()
        self.assertEqual(self.client.get(reverse("users:me")).status_code, 401)
        self.client.credentials()
        res = self.client.post(reverse("users:token-refresh"), {"refresh": str(self.refresh)}, format="json")
        self.assertEqual(res.status_code, 401, res.data)
        res = self.client.post(
            reverse("users:token-obtain"), {"email": DATA["email"], "password": PASSWORD}, format="json"
        )
        self.assertEqual(res.status_code, 401)

    def test_avatar_file_is_removed(self):
        with tempfile.TemporaryDirectory() as root, override_settings(MEDIA_ROOT=root):
            self.user.avatar.save("a.png", ContentFile(b"x"))
            storage, name = self.user.avatar.storage, self.user.avatar.name
            self.assertTrue(storage.exists(name))
            with self.captureOnCommitCallbacks(execute=True):
                self.delete()
            self.assertFalse(storage.exists(name))

    def test_wrong_or_missing_password(self):
        self.assertIn("password", self.delete("wrong").data)
        res = self.client.post(reverse("users:me-delete"), {}, format="json")
        self.assertEqual(res.status_code, 400)
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)

    def test_password_guessing_is_throttled(self):
        for _ in range(5):
            self.assertEqual(self.delete("wrong").status_code, 400)
        self.assertEqual(self.delete().status_code, 429)

    def test_requires_authentication(self):
        self.client.credentials()
        self.assertEqual(self.delete().status_code, 401)

    def test_staff_cannot_delete_themselves(self):
        CustomUser.objects.filter(pk=self.user.pk).update(is_staff=True)
        self.assertEqual(self.delete().status_code, 403)
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)
