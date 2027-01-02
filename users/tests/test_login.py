from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from users.models import CustomUser, LoginAttempt

PASSWORD = "S3cure-pass-phrase"
EMAIL = "jane@example.com"
LIMIT = {
    "WINDOW": timedelta(minutes=15),
    "PER_ACCOUNT_AND_ADDRESS": 3, "PER_ACCOUNT": 5, "PER_ADDRESS": 6,
}


@override_settings(
    LOGIN_LIMIT=LIMIT, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"]
)
class LoginTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.user = CustomUser.objects.create_user(
            email=EMAIL, password=PASSWORD, first_name="Jane", last_name="Doe"
        )

    # -- helpers ------------------------------------------------------------ #
    def login(self, password=PASSWORD, email=EMAIL, ip="10.0.0.1", **headers):
        return self.client.post(
            reverse("users:token-obtain"), {"email": email, "password": password},
            format="json", REMOTE_ADDR=ip, **headers,
        )

    def fail(self, times, **kwargs):
        for _ in range(times):
            self.assertEqual(self.login("wrong", **kwargs).status_code, 401)

    def me(self, access):
        return self.client.get(reverse("users:me"), HTTP_AUTHORIZATION=f"Bearer {access}")

    def refresh(self, refresh):
        return self.client.post(reverse("users:token-refresh"), {"refresh": refresh}, format="json")

    # -- login limit ---------------------------------------------------------- #
    def test_blocked_after_too_many_failures(self):
        self.fail(3)
        res = self.login()  # even with the right password
        self.assertEqual((res.status_code, res.data["code"]), (429, "login_blocked"))
        self.assertIn("15 min", res.data["detail"])
        self.assertEqual(self.login(email=EMAIL.upper()).status_code, 429)
        self.assertEqual(self.login(ip="10.0.0.2").status_code, 200)  # the owner elsewhere

    def test_block_ends_and_is_not_extended_by_trying(self):
        self.fail(3)
        self.assertEqual(self.login("wrong").status_code, 429)
        self.assertEqual(LoginAttempt.objects.count(), 3)
        later = timezone.now() + LIMIT["WINDOW"]
        with mock.patch("users.services.login.timezone.now", return_value=later):
            self.assertEqual(self.login().status_code, 200)
        self.assertFalse(LoginAttempt.objects.exists())  # old rows are cleaned up

    def test_success_resets_the_count(self):
        for _ in range(3):
            self.fail(2)
            self.assertEqual(self.login().status_code, 200)

    def test_one_account_attacked_from_many_addresses(self):
        for n in range(5):
            self.fail(1, ip=f"10.0.1.{n}")
        self.assertEqual(self.login(ip="10.0.2.1").status_code, 429)

    def test_many_accounts_attacked_from_one_address(self):
        for n in range(6):
            self.fail(1, email=f"user{n}@example.com")
        self.assertEqual(self.login().status_code, 429)
        self.assertEqual(self.login(ip="10.0.0.2").status_code, 200)

    def test_unknown_email_is_limited_too(self):
        self.fail(3, email="nobody@example.com")
        self.assertEqual(self.login(email="nobody@example.com").status_code, 429)

    def test_forged_proxy_header_does_not_help(self):
        for n in range(3):
            self.fail(1, HTTP_X_FORWARDED_FOR=f"1.1.1.{n}")
        self.assertEqual(self.login(HTTP_X_FORWARDED_FOR="1.1.1.9").status_code, 429)

    def test_password_reset_lifts_the_block(self):
        from users.services import set_password

        self.fail(3)
        set_password(self.user, "An0ther-pass-phrase")
        self.assertEqual(self.login("An0ther-pass-phrase").status_code, 200)

    def test_admin_login_is_limited(self):
        CustomUser.objects.create_superuser(
            email="admin@example.com", password=PASSWORD, first_name="A", last_name="B"
        )
        url = reverse("admin:login")
        data = {"username": "admin@example.com", "password": PASSWORD}
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.client.logout()
        for _ in range(3):
            self.assertContains(self.client.post(url, {**data, "password": "x"}), "correct")
        self.assertContains(self.client.post(url, data), "Too many failed login attempts")

    # -- ending all sessions --------------------------------------------------- #
    def test_logout_all_ends_every_session(self):
        first, second = self.login().data, self.login().data
        url = reverse("users:logout-all")
        self.assertEqual(self.client.post(url).status_code, 401)
        res = self.client.post(url, HTTP_AUTHORIZATION=f"Bearer {first['access']}")
        self.assertEqual(res.status_code, 204)
        for session in (first, second):
            self.assertEqual(self.me(session["access"]).status_code, 401)
            self.assertEqual(self.refresh(session["refresh"]).status_code, 401)

        new = self.login().data
        self.assertEqual(self.me(new["access"]).status_code, 200)
        self.assertEqual(self.me(self.refresh(new["refresh"]).data["access"]).status_code, 200)

    def test_session_of_a_user_deleted_from_the_database(self):
        session = self.login().data
        self.user.delete()
        res = self.refresh(session["refresh"])
        self.assertEqual((res.status_code, res.data["code"]), (401, "session_ended"))
        self.assertEqual(self.me(session["access"]).status_code, 401)

    def test_logout_all_does_not_affect_other_users(self):
        CustomUser.objects.create_user(
            email="bob@example.com", password=PASSWORD, first_name="Bob", last_name="B"
        )
        bob = self.login(email="bob@example.com").data
        jane = self.login().data
        self.client.post(reverse("users:logout-all"), HTTP_AUTHORIZATION=f"Bearer {jane['access']}")
        self.assertEqual(self.me(bob["access"]).status_code, 200)
