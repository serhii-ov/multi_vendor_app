from datetime import timedelta

import pyotp
from django.core import mail
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from audit.models import AuditEvent
from users.models import CustomUser, LoginAttempt, TwoFactor
from users.services import delete_account

PASSWORD = "S3cure-pass-phrase"
EMAIL = "jane@example.com"


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class AccountTestCase(APITestCase):
    def setUp(self):
        cache.clear()
        self.user = CustomUser.objects.create_user(
            email=EMAIL, password=PASSWORD, first_name="Jane", last_name="Doe"
        )

    def login(self, password=PASSWORD, **extra):
        self.client.force_authenticate(None)
        return self.client.post(
            reverse("users:token-obtain"), {"email": EMAIL, "password": password, **extra}, format="json"
        )

    def call(self, name, data=None, method="post"):
        self.client.force_authenticate(self.user)
        with self.captureOnCommitCallbacks(execute=True):
            return getattr(self.client, method)(reverse(f"users:{name}"), data, format="json")


class TwoFactorTests(AccountTestCase):
    def enable(self):
        res = self.call("two-factor-setup", {"password": PASSWORD})
        self.assertEqual(res.status_code, 200, res.data)
        self.assertTrue(res.data["qr_code"].startswith("data:image/svg+xml"))
        self.totp = pyotp.TOTP(res.data["secret"])
        res = self.call("two-factor-enable", {"code": self.totp.now()})
        self.assertEqual(res.status_code, 200, res.data)
        return res.data["recovery_codes"]

    def fresh_code(self):
        """Allows the current code again, instead of waiting 30 seconds."""
        TwoFactor.objects.update(last_step=0)
        return self.totp.now()

    def test_login_needs_a_code_that_works_once(self):
        self.enable()
        self.assertEqual(self.login().data["code"], "two_factor_required")
        self.assertNotIn("access", self.login().data)
        code = self.fresh_code()
        self.assertEqual(self.login(code=f"{code[:3]} {code[3:]}").status_code, 200)
        res = self.login(code=code)
        self.assertEqual((res.status_code, res.data["code"]), (401, "invalid_code"))
        self.assertEqual([m.subject for m in mail.outbox], ["Two-factor login was turned on"])

    def test_wrong_password_does_not_mention_the_code(self):
        self.enable()
        self.assertNotIn("two_factor", str(self.login("wrong").data))

    def test_guessing_codes_is_limited_and_password_only_logins_do_not_reset_it(self):
        self.enable()
        for _ in range(5):
            self.assertEqual(self.login(code="000000").status_code, 401)
            if LoginAttempt.objects.count() < 5:
                self.assertEqual(self.login().data["code"], "two_factor_required")
        self.assertEqual(self.login(code=self.fresh_code()).status_code, 429)

    def test_recovery_code_works_once(self):
        codes = self.enable()
        self.assertEqual(len(set(codes)), 10)
        self.assertEqual(self.login(code=codes[0].upper()).status_code, 200)
        self.assertEqual(self.login(code=codes[0]).status_code, 401)
        self.assertEqual(self.call("two-factor", method="get").data,
                         {"enabled": True, "recovery_codes_left": 9})
        self.assertNotIn(codes[1], str(TwoFactor.objects.get().recovery_codes))

        new = self.call("two-factor-recovery-codes", {"password": PASSWORD, "code": codes[1]})
        self.assertEqual(new.status_code, 200, new.data)
        self.assertEqual(self.login(code=codes[2]).status_code, 401)
        self.assertEqual(self.login(code=new.data["recovery_codes"][0]).status_code, 200)

    def test_setup_does_nothing_until_confirmed(self):
        self.assertIn("password", self.call("two-factor-setup", {"password": "x"}).data)
        self.assertEqual(self.call("two-factor-enable", {"code": "123456"}).status_code, 409)
        self.call("two-factor-setup", {"password": PASSWORD})
        self.assertEqual(self.call("two-factor-enable", {"code": "abc"}).status_code, 400)
        self.assertEqual(self.login().status_code, 200)

    def test_disable_needs_password_and_code(self):
        self.enable()
        self.assertEqual(self.call("two-factor-setup", {"password": PASSWORD}).status_code, 409)
        for data in ({"password": "x", "code": self.fresh_code()}, {"password": PASSWORD, "code": "1"}):
            self.assertEqual(self.call("two-factor-disable", data).status_code, 400)
        res = self.call("two-factor-disable", {"password": PASSWORD, "code": self.fresh_code()})
        self.assertEqual(res.status_code, 204)
        self.assertEqual(self.login().status_code, 200)

    def test_admin_site_needs_the_code_too(self):
        self.enable()
        self.client.force_authenticate(None)
        CustomUser.objects.update(is_staff=True, is_superuser=True)
        url, data = reverse("admin:login"), {"username": EMAIL, "password": PASSWORD}
        self.assertContains(self.client.get(url), 'name="code"')
        self.assertContains(self.client.post(url, data), "Enter the code")
        self.assertEqual(self.client.post(url, {**data, "code": self.fresh_code()}).status_code, 302)


class ActivityAndExportTests(AccountTestCase):
    def test_activity_is_personal(self):
        self.login("wrong")
        self.login()
        self.call("logout-all")
        other = CustomUser.objects.create_user("b@example.com", None, first_name="B", last_name="B")
        AuditEvent.objects.create(action="account.login", actor=other)
        res = self.call("me-activity", method="get")
        self.assertEqual([e["action"] for e in res.data["results"]], ["account.logout_all", "account.login"])

    def test_export(self):
        res = self.call("me-export")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["profile"]["email"], EMAIL)
        self.assertLessEqual({"activity", "businesses", "invitations"}, set(res.data))
        self.assertNotIn(self.user.password, res.content.decode())

    def test_deleting_the_account_erases_it_from_the_history(self):
        self.login()
        TwoFactor.objects.create(user=self.user, secret="x", confirmed_at=timezone.now())
        AuditEvent.objects.create(action="invitation.sent", details={"email": EMAIL, "x": 1})
        delete_account(self.user)
        self.assertFalse(TwoFactor.objects.exists())
        self.assertEqual([(e.action, e.details) for e in AuditEvent.objects.all()],
                         [("invitation.sent", {"x": 1})])

    def test_events_cannot_be_changed(self):
        event = AuditEvent.objects.create(action="account.login", actor=self.user)
        event.created_at -= timedelta(days=1)
        self.assertRaises(TypeError, event.save)
