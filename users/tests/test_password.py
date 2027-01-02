import re
from datetime import timedelta
from unittest import mock

from django.core import mail
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from outbox.models import QueuedEmail
from users.models import CustomUser

OLD = "S3cure-pass-phrase"
NEW = "An0ther-pass-phrase"
EMAIL = "jane@example.com"
SEND = "django.core.mail.backends.locmem.EmailBackend.send_messages"


@override_settings(
    FRONTEND_PASSWORD_RESET_URL="https://app.test/password/reset?uid={uid}&token={token}",
    DEMO_MESSAGES=False,
)
class PasswordTests(APITestCase):
    def setUp(self):
        cache.clear()  # throttling and the email cooldown
        self.user = CustomUser.objects.create_user(
            email=EMAIL, password=OLD, first_name="Jane", last_name="Doe"
        )

    # -- helpers ------------------------------------------------------------ #
    def post(self, name, data, access=None):
        headers = {"HTTP_AUTHORIZATION": f"Bearer {access}"} if access else {}
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(reverse(f"users:{name}"), data, format="json", **headers)

    def login(self, password):
        return self.post("token-obtain", {"email": EMAIL, "password": password})

    def me(self, access):
        return self.client.get(reverse("users:me"), HTTP_AUTHORIZATION=f"Bearer {access}")

    def change(self, access, current=OLD, new=NEW, confirm=None):
        return self.post("password-change", {
            "current_password": current, "new_password": new,
            "new_password_confirm": new if confirm is None else confirm,
        }, access)

    def request_link(self, email=EMAIL):
        res = self.post("password-reset", {"email": email})
        self.assertEqual(res.status_code, 200, res.data)
        return res

    def link(self):
        self.request_link()
        uid, token = re.search(r"uid=(\S+)&token=(\S+)", mail.outbox[-1].body).groups()
        return {"uid": uid, "token": token}

    def reset(self, link, new=NEW, confirm=None):
        return self.post("password-reset-confirm", {
            **link, "new_password": new, "new_password_confirm": new if confirm is None else confirm,
        })

    # -- change -------------------------------------------------------------- #
    def test_change_ends_other_sessions_and_returns_a_new_one(self):
        old = self.login(OLD).data
        res = self.change(old["access"])
        self.assertEqual(res.status_code, 200, res.data)

        self.assertEqual(self.me(old["access"]).status_code, 401)
        self.assertEqual(self.post("token-refresh", {"refresh": old["refresh"]}).status_code, 401)
        self.assertEqual(self.me(res.data["access"]).status_code, 200)
        refreshed = self.post("token-refresh", {"refresh": res.data["refresh"]})
        self.assertEqual(self.me(refreshed.data["access"]).status_code, 200)

        self.assertEqual(self.login(OLD).status_code, 401)
        self.assertEqual(self.login(NEW).status_code, 200)
        self.assertEqual([m.subject for m in mail.outbox], ["Your password was changed"])

    def test_change_rejects_bad_input(self):
        access = self.login(OLD).data["access"]
        self.assertIn("current_password", self.change(access, current="wrong").data)
        self.assertIn("new_password_confirm", self.change(access, confirm="other").data)
        self.assertIn("new_password", self.change(access, new="12345678").data)
        self.assertIn("new_password", self.change(access, new=OLD).data)
        self.assertEqual(self.login(OLD).status_code, 200)
        self.assertEqual(mail.outbox, [])

    def test_change_requires_login_and_is_throttled(self):
        self.assertEqual(self.change(None).status_code, 401)
        access = self.login(OLD).data["access"]
        codes = [self.change(access, current="wrong").status_code for _ in range(11)]
        self.assertEqual(codes, [400] * 10 + [429])

    # -- reset --------------------------------------------------------------- #
    def test_reset(self):
        old = self.login(OLD).data
        link = self.link()
        res = self.reset(link)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(self.me(old["access"]).status_code, 401)
        self.assertEqual(self.login(OLD).status_code, 401)
        self.assertEqual(self.login(NEW).status_code, 200)

        res = self.reset(link, new="Th1rd-pass-phrase")  # works once
        self.assertEqual((res.status_code, res.data["code"]), (404, "invalid_token"))

    def test_bad_password_does_not_use_up_the_link(self):
        link = self.link()
        self.assertIn("new_password", self.reset(link, new="12345678").data)
        self.assertIn("new_password_confirm", self.reset(link, confirm="other").data)
        self.assertEqual(self.reset(link).status_code, 200)

    def test_unknown_and_inactive_accounts_look_the_same(self):
        known = self.request_link().data
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(self.request_link("nobody@example.com").data, known)
        cache.clear()
        CustomUser.objects.update(is_active=False)
        self.assertEqual(self.request_link().data, known)
        self.assertEqual(len(mail.outbox), 1)

    def test_link_is_in_the_answer_only_for_demonstrations(self):
        self.assertIsNone(self.request_link().data["demo_message"])
        self.assertIsNone(self.request_link("nobody@example.com").data["demo_message"])

        with override_settings(DEMO_MESSAGES=True):
            message = self.request_link().data["demo_message"]  # without waiting a minute
            self.assertIn(message["link"], message["text"])
            unknown = self.request_link("nobody@example.com").data["demo_message"]
        self.assertIsNone(unknown["link"])
        self.assertIn("no active account", unknown["text"])

        uid, token = re.search(r"uid=(\S+)&token=(\S+)", message["link"]).groups()
        self.assertEqual(self.reset({"uid": uid, "token": token}).status_code, 200)

    def test_mail_failure_does_not_reveal_the_account(self):
        with mock.patch(SEND, side_effect=OSError), self.assertLogs("django", "ERROR"):
            self.request_link()

    @override_settings(EMAILS_IN_BACKGROUND=True)
    def test_answer_does_not_wait_for_the_mail_server(self):
        """Else its time would reveal that the account exists."""
        with mock.patch(SEND) as send:
            self.request_link()
        send.assert_not_called()
        email = QueuedEmail.objects.get()
        self.assertEqual((email.to, email.urgent), (EMAIL, True))
        self.assertLessEqual(email.expires_at, timezone.now() + timedelta(hours=1))

    def test_repeated_requests_send_one_email(self):
        self.request_link()
        self.request_link(EMAIL.upper())
        self.assertEqual(len(mail.outbox), 1)

    def test_invalid_and_expired_links(self):
        link = self.link()
        for bad in ({"uid": "%%%"}, {"uid": "_w"}, {"uid": "YWJj"}, {"token": "x"}):
            self.assertEqual(self.reset({**link, **bad}).status_code, 404, bad)
        with override_settings(PASSWORD_RESET_TIMEOUT=-1):
            self.assertEqual(self.reset(link).status_code, 404)
        self.assertEqual(self.login(OLD).status_code, 200)
