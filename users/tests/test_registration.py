import re
from datetime import timedelta
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlparse

import requests
from django.conf import settings
from django.core import mail
from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from outbox.models import QueuedEmail
from users import sms
from users.models import CustomUser, PendingRegistration, PhoneQuota
from users.services import purge_expired_registrations

PAYLOAD = {
    "email": "Jane.Doe@Example.com",
    "phone_number": "+38 (050) 123-45-67",
    "first_name": "Jane",
    "last_name": "Doe",
    "password": "S3cure-pass-phrase",
    "password_confirm": "S3cure-pass-phrase",
    "terms_accepted": True,
}

NO_COOLDOWN = {
    "PHONE_CODE_RESEND_COOLDOWN": timedelta(0),
    "EMAIL_RESEND_COOLDOWN": timedelta(0),
}


@override_settings(
    SMS_BACKEND="users.sms.LocMemSMSBackend",
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    TERMS_VERSION="test-1",
    DEMO_MESSAGES=False,
    FRONTEND_CONFIRM_URL="https://app.test/register/confirm?token={token}",
)
class RegistrationFlowTests(APITestCase):
    def setUp(self):
        sms.outbox.clear()
        cache.clear()  # throttling

    def test_link_leads_back_to_the_business(self):
        business = "0b0e7a52-7d5c-4f0e-9a55-6d1f5ef6a001"
        reg_id = self.register().data["registration_id"]
        res = self.verify(reg_id, self.last_code(), business="https://evil.test")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(self.verify(reg_id, self.last_code(), business=business).status_code, 200)
        self.assertIn(f"&business={business}\n", mail.outbox[-1].body)
        with override_settings(REGISTRATION={**settings.REGISTRATION, **NO_COOLDOWN}):
            self.resend_email(reg_id, business=business)
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn(f"&business={business}\n", mail.outbox[-1].body)
        self.assertEqual(self.confirm(self.last_token()).status_code, 200)

    # -- helpers ------------------------------------------------------------ #
    def register(self, **overrides):
        return self.client.post(reverse("users:register"), {**PAYLOAD, **overrides}, format="json")

    def last_code(self):
        return re.search(r"\b(\d{6})\b", sms.outbox[-1]["body"]).group(1)

    def last_token(self):
        url = re.search(r"https?://\S+", mail.outbox[-1].body).group(0)
        return parse_qs(urlparse(url).query)["token"][0]

    def confirm(self, token, password=PAYLOAD["password"]):
        return self.client.post(
            reverse("users:register-confirm-email"), {"token": token, "password": password}, format="json"
        )

    def verify(self, reg_id, code, **data):
        with self.captureOnCommitCallbacks(execute=True):  # sends the email
            return self.client.post(
                reverse("users:register-verify-phone"),
                {"registration_id": reg_id, "code": code, **data}, format="json",
            )

    def resend_email(self, reg_id, **data):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(
                reverse("users:register-resend-email"), {"registration_id": reg_id, **data}, format="json")

    def run_until_email(self):
        reg_id = self.register().data["registration_id"]
        self.assertEqual(self.verify(reg_id, self.last_code()).status_code, 200)
        return reg_id

    def test_links_in_names_are_rejected(self):
        for field in ("first_name", "last_name"):
            res = self.register(**{field: "Win a prize at evil.com"})
            self.assertEqual((res.status_code, list(res.data)), (400, [field]))
        self.assertFalse(PendingRegistration.objects.exists())

    # -- demonstration mode --------------------------------------------------- #
    def test_messages_are_not_in_the_response(self):
        res = self.register()
        self.assertIsNone(res.data["demo_message"])
        self.assertNotIn(self.last_code(), res.content.decode().replace(res.data["registration_id"], ""))
        res = self.verify(res.data["registration_id"], self.last_code())
        self.assertIsNone(res.data["demo_message"])
        self.assertNotIn(self.last_token(), res.content.decode())

    @override_settings(DEMO_MESSAGES=True, REGISTRATION=NO_COOLDOWN)
    def test_demo_shows_messages_only_to_who_requested_them(self):
        res = self.register()
        reg_id = res.data["registration_id"]
        self.assertIn(self.last_code(), res.data["demo_message"]["text"])
        res = self.client.post(reverse("users:register-resend-code"), {"registration_id": reg_id}, format="json")
        self.assertIn(self.last_code(), res.data["demo_message"]["text"])
        res = self.verify(reg_id, self.last_code())
        self.assertIn(self.last_token(), res.data["demo_message"]["link"])
        self.assertIn(mail.outbox[-1].body, res.data["demo_message"]["text"])
        res = self.client.get(reverse("users:register-status", args=[reg_id]))
        self.assertIsNone(res.data["demo_message"])

    # -- happy path ----------------------------------------------------------- #
    def test_full_flow(self):
        res = self.register()
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data["status"], "awaiting_phone")
        self.assertEqual(len(sms.outbox), 1)
        self.assertEqual(sms.outbox[0]["to"], "+380501234567")
        self.assertFalse(CustomUser.objects.exists())

        reg_id = res.data["registration_id"]
        res = self.verify(reg_id, self.last_code())
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data["status"], "awaiting_email")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["jane.doe@example.com"])
        self.assertFalse(CustomUser.objects.exists())

        token = self.last_token()
        self.assertIn(f"https://app.test/register/confirm?token={token}", mail.outbox[0].body)
        res = self.confirm(token)
        self.assertEqual(res.status_code, 200, res.data)

        user = CustomUser.objects.get()
        self.assertEqual(user.email, "jane.doe@example.com")
        self.assertEqual(user.phone_number, "+380501234567")
        self.assertTrue(user.is_phone_verified)
        self.assertTrue(user.is_email_verified)
        self.assertIsNotNone(user.terms_accepted_at)
        self.assertEqual(user.terms_version, "test-1")
        self.assertTrue(user.check_password(PAYLOAD["password"]))

        # No second copy of the personal data is kept
        reg = PendingRegistration.objects.get()
        self.assertEqual((reg.status, reg.user), ("completed", user))
        for field in ("email", "phone_number", "first_name", "last_name", "password",
                      "phone_code_hash", "email_token_hash"):
            self.assertEqual(getattr(reg, field), "", field)
        res = self.client.post(
            reverse("users:register-resend-email"), {"registration_id": reg_id}, format="json"
        )
        self.assertEqual((res.status_code, res.data["code"]), (409, "already_completed"))

        # Link is single-use
        self.assertEqual(self.confirm(token).status_code, 404)

    def test_purge_deletes_only_expired_registrations(self):
        now = timezone.now()
        for status in ("awaiting_phone", "awaiting_email", "completed"):
            for hours in (-1, 1):
                PendingRegistration.objects.create(
                    status=status, email="a@example.com", phone_number="+380501234567",
                    terms_version="1", expires_at=now + timedelta(hours=hours),
                )
        self.assertEqual(purge_expired_registrations(), 3)
        self.assertEqual(PendingRegistration.objects.filter(expires_at__gt=now).count(), 3)

    def test_confirm_via_post_returns_jwt_and_user_can_log_in(self):
        self.run_until_email()
        token = self.last_token()
        res = self.confirm(token)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertIn("access", res.data)

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['access']}")
        me = self.client.get(reverse("users:me"))
        self.assertEqual(me.status_code, 200)
        self.assertTrue(me.data["is_email_verified"])

        self.client.credentials()
        login = self.client.post(
            reverse("users:token-obtain"),
            {"email": "jane.doe@example.com", "password": PAYLOAD["password"]}, format="json",
        )
        self.assertEqual(login.status_code, 200, login.data)

    # -- step 1 validation ---------------------------------------------------- #
    def test_terms_must_be_accepted(self):
        res = self.register(terms_accepted=False)
        self.assertEqual(res.status_code, 400)
        self.assertIn("terms_accepted", res.data)

    def test_password_mismatch_and_weak_password(self):
        self.assertIn("password_confirm", self.register(password_confirm="other-pass-123").data)
        self.assertIn("password", self.register(password="123", password_confirm="123").data)

    def test_invalid_phone(self):
        self.assertIn("phone_number", self.register(phone_number="0501234567").data)

    def test_existing_email_or_phone_rejected(self):
        CustomUser.objects.create_user("jane.doe@example.com", "x", first_name="J", last_name="D")
        res = self.register()
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.data["code"], "email_taken")

        res = self.register(email="other@example.com", phone_number="+12025550100")
        self.assertEqual(res.status_code, 201)
        CustomUser.objects.create_user(
            "third@example.com", "x", first_name="J", last_name="D", phone_number="+12025550199"
        )
        res = self.register(email="fourth@example.com", phone_number="+12025550199")
        self.assertEqual(res.data["code"], "phone_taken")

    # -- step 2 --------------------------------------------------------------- #
    def test_wrong_code_counts_attempts_then_locks(self):
        reg_id = self.register().data["registration_id"]
        good = self.last_code()
        bad = "000000" if good != "000000" else "111111"
        for _ in range(5):
            self.assertEqual(self.verify(reg_id, bad).data["code"], "invalid_code")
        res = self.verify(reg_id, good)
        self.assertEqual(res.status_code, 429)
        self.assertEqual(res.data["code"], "too_many_attempts")

    @override_settings(REGISTRATION=NO_COOLDOWN)
    def test_resend_code_invalidates_old_code_and_resets_attempts(self):
        reg_id = self.register().data["registration_id"]
        old = self.last_code()
        res = self.client.post(reverse("users:register-resend-code"), {"registration_id": reg_id}, format="json")
        self.assertEqual(res.status_code, 200, res.data)
        new = self.last_code()
        if old != new:
            self.assertEqual(self.verify(reg_id, old).data["code"], "invalid_code")
        self.assertEqual(self.verify(reg_id, new).status_code, 200)

    def test_resend_code_cooldown(self):
        reg_id = self.register().data["registration_id"]
        res = self.client.post(reverse("users:register-resend-code"), {"registration_id": reg_id}, format="json")
        self.assertEqual(res.status_code, 429)
        self.assertEqual(res.data["code"], "resend_cooldown")

    def test_expired_code(self):
        reg_id = self.register().data["registration_id"]
        PendingRegistration.objects.filter(pk=reg_id).update(
            phone_code_expires_at=timezone.now() - timedelta(seconds=1)
        )
        self.assertEqual(self.verify(reg_id, self.last_code()).data["code"], "code_expired")

    def test_code_must_be_six_digits(self):
        reg_id = self.register().data["registration_id"]
        self.assertEqual(self.verify(reg_id, "12345").status_code, 400)

    def test_cannot_confirm_email_before_phone(self):
        res = self.confirm("whatever")
        self.assertEqual(res.status_code, 404)
        self.assertFalse(CustomUser.objects.exists())

    def test_sms_failure_does_not_leave_registration(self):
        with mock.patch("users.services.phone_verification.send_sms", side_effect=sms.SMSDeliveryError("down")):
            res = self.register()
        self.assertEqual(res.status_code, 502)
        self.assertFalse(PendingRegistration.objects.exists())

    def test_twilio_has_a_time_limit(self):
        backend = sms.TwilioSMSBackend
        with (
            override_settings(TWILIO_ACCOUNT_SID="AC1", TWILIO_AUTH_TOKEN="x", TWILIO_FROM_NUMBER="+15005550006"),
            mock.patch("requests.Session.send", side_effect=requests.Timeout) as send,
            self.assertLogs("users.sms", "ERROR"), self.assertRaises(sms.SMSDeliveryError),
        ):
            backend().send("+380501234567", "Hi")
        self.assertEqual(send.call_args.kwargs["timeout"], sms.TIMEOUT)

    def test_mail_server_is_down(self):
        """The person goes on, and the email comes later: only the one with the link that works."""
        reg_id = self.register(first_name="O'Brien & Co").data["registration_id"]
        code = self.last_code()
        with (
            mock.patch("django.core.mail.backends.locmem.EmailBackend.send_messages", side_effect=TimeoutError),
            self.assertLogs("django", "ERROR"),
        ):
            self.assertEqual(self.verify(reg_id, code).status_code, 200)
        self.assertEqual(QueuedEmail.objects.count(), 1)
        with override_settings(REGISTRATION=NO_COOLDOWN):
            self.assertEqual(self.resend_email(reg_id).status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertFalse(QueuedEmail.objects.exists())
        self.assertIn("Hi O'Brien & Co,", mail.outbox[0].body)
        self.assertIn("Hi O&#x27;Brien &amp; Co,", mail.outbox[0].alternatives[0][0])  # HTML
        self.assertEqual(self.confirm(self.last_token()).status_code, 200)

    # -- step 3 --------------------------------------------------------------- #
    def test_owner_of_the_email_cannot_complete_a_sign_up_of_someone_else(self):
        """Else the other person would know the password of an account with this email."""
        self.run_until_email()
        token = self.last_token()
        res = self.confirm(token, "password-of-the-victim")
        self.assertEqual((res.status_code, res.data["code"]), (400, "wrong_password"))
        self.assertEqual(self.confirm(token, "").status_code, 400)
        url = reverse("users:register-confirm-email")
        self.assertIn("password", self.client.post(url, {"token": token}, format="json").data)
        self.assertFalse(CustomUser.objects.exists())
        login = self.client.post(
            reverse("users:token-obtain"),
            {"email": "jane.doe@example.com", "password": PAYLOAD["password"]}, format="json",
        )
        self.assertEqual(login.status_code, 401)
        # A typo does not use up the link
        self.assertEqual(self.confirm(token).status_code, 200)

    def test_opening_a_link_never_completes_a_sign_up(self):
        self.run_until_email()
        res = self.client.get(
            reverse("users:register-confirm-email"),
            {"token": self.last_token(), "password": PAYLOAD["password"]},
        )
        self.assertEqual(res.status_code, 405)
        self.assertFalse(CustomUser.objects.exists())

    @override_settings(REGISTRATION=NO_COOLDOWN)
    def test_resent_email_replaces_old_link(self):
        reg_id = self.run_until_email()
        old_token = self.last_token()
        res = self.resend_email(reg_id)
        self.assertEqual(res.status_code, 200, res.data)
        new_token = self.last_token()
        self.assertEqual(self.confirm(old_token).status_code, 404)
        self.assertEqual(self.confirm(new_token).status_code, 200)

    def test_expired_registration(self):
        reg_id = self.run_until_email()
        token = self.last_token()
        PendingRegistration.objects.filter(pk=reg_id).update(expires_at=timezone.now())
        res = self.confirm(token)
        self.assertEqual(res.status_code, 410)
        self.assertFalse(CustomUser.objects.exists())

    def test_email_taken_meanwhile_by_parallel_signup(self):
        self.run_until_email()
        token = self.last_token()
        CustomUser.objects.create_user("JANE.DOE@example.com", "x", first_name="J", last_name="D")
        res = self.confirm(token)
        self.assertEqual(res.status_code, 409)
        self.assertEqual(CustomUser.objects.count(), 1)

    def test_sms_to_one_number_are_limited_whoever_asks(self):
        def ask(n, phone="+380501234567"):
            return self.client.post(
                reverse("users:register"), {**PAYLOAD, "email": f"p{n}@example.com", "phone_number": phone},
                format="json", REMOTE_ADDR=f"10.0.0.{n}",
            )

        self.assertEqual(ask(0).status_code, 201)
        res = ask(1)
        self.assertEqual((res.status_code, res.data["code"]), (429, "resend_cooldown"))
        with override_settings(REGISTRATION=NO_COOLDOWN):
            self.assertEqual([ask(n).status_code for n in range(2, 11)], [201] * 9)
            res = ask(11)
            self.assertEqual((res.status_code, res.data["code"]), (429, "too_many_codes"))
            self.assertEqual(ask(12, "+380501234568").status_code, 201)
            self.assertEqual(len(sms.outbox), 11)
            PhoneQuota.objects.update(window_start=timezone.now() - timedelta(days=1))
            self.assertEqual(ask(13).status_code, 201)

    @override_settings(REGISTRATION={**NO_COOLDOWN, "SMS_MAX_PER_HOUR": 2})
    def test_total_number_of_sms_is_limited(self):
        codes = [self.register(email=f"p{n}@example.com", phone_number=f"+38050123456{n}").status_code
                 for n in range(3)]
        self.assertEqual(codes, [201, 201, 503])
        self.assertEqual(PendingRegistration.objects.count(), 2)

    @override_settings(REGISTRATION=NO_COOLDOWN)
    def test_completion_removes_other_pending_signups(self):
        self.register()  # abandoned attempt
        token_reg = self.run_until_email()
        token = self.last_token()
        self.confirm(token)
        self.assertEqual(list(PendingRegistration.objects.values_list("pk", flat=True)),
                         [PendingRegistration.objects.get(pk=token_reg).pk])

    def test_status_endpoint_masks_phone(self):
        reg_id = self.register().data["registration_id"]
        res = self.client.get(reverse("users:register-status", args=[reg_id]))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["phone_number"], "+380*******67")


class CustomUserModelTests(APITestCase):
    def test_email_is_normalized_and_case_insensitive_unique(self):
        CustomUser.objects.create_user("A@B.com", "pw", first_name="a", last_name="b")
        self.assertEqual(CustomUser.objects.get().email, "a@b.com")
        with self.assertRaises(Exception):
            CustomUser.objects.create_user("a@B.COM", "pw", first_name="a", last_name="b")

    def test_superuser(self):
        u = CustomUser.objects.create_superuser("admin@x.com", "pw", first_name="a", last_name="b")
        self.assertTrue(u.is_staff and u.is_superuser)

    def test_blank_phone_stored_as_null(self):
        CustomUser.objects.create_user("a@x.com", "pw", first_name="a", last_name="b", phone_number="")
        CustomUser.objects.create_user("b@x.com", "pw", first_name="a", last_name="b", phone_number="")
        self.assertEqual(CustomUser.objects.filter(phone_number__isnull=True).count(), 2)


class LegalPagesTests(SimpleTestCase):
    def page(self, name):
        return (Path(settings.BASE_DIR) / f"frontend/src/pages/{name}.tsx").read_text()

    def test_version_of_the_terms(self):
        """Accounts save which version was accepted, so it must be the one people can read."""
        version = re.search(r'TERMS_VERSION = "([^"]+)"', self.page("TermsPage")).group(1)
        self.assertEqual(version, settings.TERMS_VERSION)

    def test_privacy_policy_promises_the_real_periods(self):
        page = self.page("PrivacyPage")
        block = re.search(r"const DAYS = {(.*?)}", page, re.DOTALL).group(1)
        days = {name: int(value) for name, value in re.findall(r"(\w+): (\d+)", block)}
        self.assertEqual(days, {name: period.days for name, period in settings.RETENTION.items()})
        hours = int(re.search(r"SIGN_UP_HOURS = (\d+)", page).group(1))
        self.assertEqual(timedelta(hours=hours), settings.REGISTRATION["REGISTRATION_TTL"])
