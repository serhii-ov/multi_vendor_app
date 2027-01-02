import re
from datetime import timedelta
from unittest import mock

from django.core import mail
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from audit.models import AuditEvent
from audit.services import Action, record
from users import sms
from users.models import ContactChange, CustomUser
from users.services import delete_account, purge_contact_changes, set_password

PASSWORD = "S3cure-pass-phrase"
NEW_EMAIL, NEW_PHONE = "new@example.com", "+380501234567"


@override_settings(
    SMS_BACKEND="users.sms.LocMemSMSBackend",
    DEMO_MESSAGES=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class ContactChangeTests(APITestCase):
    def setUp(self):
        cache.clear()  # throttling
        sms.outbox.clear()
        self.user = CustomUser.objects.create_user(
            "jane@example.com", PASSWORD, first_name="Jane", last_name="Doe",
            phone_number="+12025550123", is_email_verified=True, is_phone_verified=True,
        )
        self.client.force_authenticate(self.user)

    # -- helpers ------------------------------------------------------------ #
    def post(self, name, **data):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(reverse(f"users:{name}"), data, format="json")

    def start_email(self, email=NEW_EMAIL, password=PASSWORD):
        return self.post("me-email", email=email, password=password)

    def start_phone(self, phone=NEW_PHONE, password=PASSWORD):
        return self.post("me-phone", phone_number=phone, password=password)

    def code_from(self, text):
        return re.search(r"\b(\d{6})\b", text).group(1)

    def emailed_code(self, to=NEW_EMAIL):
        return self.code_from([m for m in mail.outbox if m.to == [to]][-1].body)

    def skip_cooldown(self):
        ContactChange.objects.update(sent_at=timezone.now() - timedelta(minutes=2))

    def assertCode(self, res, status, code):
        self.assertEqual((res.status_code, res.data.get("code")), (status, code), res.data)

    # -- email ---------------------------------------------------------------- #
    def test_change_email(self):
        self.assertEqual(self.start_email(" New@Example.com ").status_code, 204)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "jane@example.com")  # not confirmed yet
        self.assertCountEqual([m.to[0] for m in mail.outbox], [NEW_EMAIL, "jane@example.com"])
        code = self.emailed_code()
        self.assertNotIn(code, [m for m in mail.outbox if m.to != [NEW_EMAIL]][0].body)

        mail.outbox.clear()
        res = self.post("me-email-confirm", code=code)
        self.assertEqual((res.status_code, res.data["email"], res.data["is_email_verified"]),
                         (200, NEW_EMAIL, True))
        self.assertEqual([m.to for m in mail.outbox], [["jane@example.com"]])
        self.assertTrue(AuditEvent.objects.filter(action=Action.EMAIL_CHANGED, actor=self.user).exists())
        self.assertCode(self.post("me-email-confirm", code=code), 409, "not_started")  # works once

        self.client.force_authenticate(None)
        for email, status in (("jane@example.com", 401), (NEW_EMAIL, 200)):
            self.assertEqual(self.post("token-obtain", email=email, password=PASSWORD).status_code, status)

    def test_old_address_does_not_stay_in_the_history_of_businesses(self):
        record(Action.INVITATION_SENT, email="jane@example.com")
        self.start_email()
        self.post("me-email-confirm", code=self.emailed_code())
        delete_account(CustomUser.objects.get(pk=self.user.pk))
        self.assertFalse(AuditEvent.objects.filter(details__has_key="email").exists())
        self.assertFalse(ContactChange.objects.exists())

    # -- phone ---------------------------------------------------------------- #
    def test_change_phone(self):
        self.assertEqual(self.start_phone("+38 (050) 123-45-67").status_code, 204)
        self.assertEqual(sms.outbox[-1]["to"], NEW_PHONE)
        res = self.post("me-phone-confirm", code=self.code_from(sms.outbox[-1]["body"]))
        self.assertEqual((res.status_code, res.data["phone_number"]), (200, NEW_PHONE))
        self.assertEqual([m.to for m in mail.outbox], [["jane@example.com"]])

    def test_add_a_first_phone(self):
        CustomUser.objects.filter(pk=self.user.pk).update(phone_number=None, is_phone_verified=False)
        self.user.refresh_from_db()
        self.start_phone()
        res = self.post("me-phone-confirm", code=self.code_from(sms.outbox[-1]["body"]))
        self.assertEqual((res.data["phone_number"], res.data["is_phone_verified"]), (NEW_PHONE, True))

    def test_failed_sms_can_be_retried_at_once(self):
        with mock.patch("users.services.contact_change.send_sms", side_effect=sms.SMSDeliveryError):
            self.assertCode(self.start_phone(), 502, "sms_failed")
        self.assertEqual(self.start_phone().status_code, 204)

    # -- demonstration mode --------------------------------------------------- #
    def test_messages_are_not_in_the_response(self):
        for res in (self.start_email(), self.start_phone()):
            self.assertEqual((res.status_code, res.content), (204, b""))

    @override_settings(DEMO_MESSAGES=True)
    def test_demo_shows_the_messages(self):
        res = self.start_email()
        self.assertEqual(res.status_code, 200)
        self.assertIn(self.emailed_code(), res.data["text"])
        res = self.start_phone()
        self.assertEqual((res.status_code, res.data["text"]), (200, sms.outbox[-1]["body"]))

    # -- what is refused --------------------------------------------------------- #
    def test_password_and_login_are_required(self):
        for res in (self.start_email(password="wrong"), self.start_phone(password="wrong")):
            self.assertEqual((res.status_code, list(res.data)), (400, ["password"]))
        self.assertEqual((mail.outbox, sms.outbox), ([], []))
        self.client.force_authenticate(None)
        for name in ("me-email", "me-email-confirm", "me-phone", "me-phone-confirm"):
            self.assertEqual(self.post(name).status_code, 401)

    def test_invalid_or_unchanged_values(self):
        for value in ("nonsense", "JANE@example.com"):
            self.assertEqual(list(self.start_email(value).data), ["email"])
        for value in ("123", "+1 202 555 0123"):
            self.assertEqual(list(self.start_phone(value).data), ["phone_number"])

    def test_taken_before_or_while_waiting(self):
        other = CustomUser.objects.create_user(
            "ben@example.com", "x", first_name="B", last_name="C", phone_number="+12025550199")
        self.assertCode(self.start_email("Ben@example.com"), 409, "email_taken")
        self.assertCode(self.start_phone("+12025550199"), 409, "phone_taken")
        self.start_email()
        CustomUser.objects.filter(pk=other.pk).update(email=NEW_EMAIL)
        self.assertCode(self.post("me-email-confirm", code=self.emailed_code()), 409, "email_taken")
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "jane@example.com")

    def test_code_belongs_to_one_user_and_kind(self):
        self.start_email()
        code = self.emailed_code()
        self.assertCode(self.post("me-phone-confirm", code=code), 409, "not_started")
        self.client.force_authenticate(CustomUser.objects.create_user(
            "eve@example.com", "x", first_name="E", last_name="V"))
        self.assertCode(self.post("me-email-confirm", code=code), 409, "not_started")

    def test_wrong_codes_are_counted(self):
        self.start_email()
        code = self.emailed_code()
        wrong = "000000" if code != "000000" else "111111"
        for _n in range(5):
            self.assertCode(self.post("me-email-confirm", code=wrong), 400, "invalid_code")
        self.assertCode(self.post("me-email-confirm", code=code), 429, "too_many_attempts")

    def test_expired_code(self):
        self.start_email()
        ContactChange.objects.update(sent_at=timezone.now() - timedelta(minutes=11))
        self.assertCode(self.post("me-email-confirm", code=self.emailed_code()), 400, "code_expired")

    def test_new_code_replaces_the_old_one_and_the_warning_is_sent_once(self):
        self.start_email()
        old = self.emailed_code()
        self.assertCode(self.start_email(), 429, "resend_cooldown")
        self.skip_cooldown()
        self.start_email()
        self.assertEqual(sum(m.to == ["jane@example.com"] for m in mail.outbox), 1)
        new = self.emailed_code()
        if new != old:
            self.assertCode(self.post("me-email-confirm", code=old), 400, "invalid_code")
        self.assertEqual(self.post("me-email-confirm", code=new).status_code, 200)

    def test_daily_limit(self):
        for _n in range(5):
            self.assertEqual(self.start_email().status_code, 204)
            self.skip_cooldown()
        self.assertCode(self.start_email(), 429, "too_many_codes")
        self.assertEqual(purge_contact_changes(), 0)
        ContactChange.objects.update(window_start=timezone.now() - timedelta(days=1))
        self.assertEqual(self.start_email().status_code, 204)

    def test_password_change_cancels_the_request(self):
        self.start_email()
        set_password(self.user, "An0ther-pass-phrase")
        self.assertCode(self.post("me-email-confirm", code=self.emailed_code()), 409, "not_started")
