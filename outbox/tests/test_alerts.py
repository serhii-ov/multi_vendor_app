import logging
from datetime import timedelta
from threading import enumerate as threads
from unittest.mock import patch

from django.conf import settings
from django.core import mail
from django.core.checks import Error, Warning, run_checks
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from common.alerts import MAX_PER_HOUR, AlertHandler
from outbox.models import QueuedEmail
from outbox.services import queue_email


def wait():
    for thread in threads():
        if thread.name == "alert":
            thread.join(5)


@override_settings(ALERT_EMAIL="office@example.com")
class AlertTests(TestCase):
    def setUp(self):
        self.logger = logging.Logger("shop")
        self.logger.addHandler(AlertHandler(level=logging.ERROR))

    def fail(self, text="Broken", *args):
        try:
            raise ValueError("Key (email)=(ann@example.com) already exists")
        except ValueError:
            self.logger.exception(text, *args)
        wait()

    def test_without_personal_data(self):
        self.fail("SMS to %s failed", "+380501234567")
        [email] = mail.outbox
        self.assertEqual((email.to, email.subject), (["office@example.com"], "[Booking] ValueError, SMS to %s failed"))
        self.assertIn("test_alerts.py", email.body)
        for private in ("ann@", "+380"):
            self.assertNotIn(private, email.body)

    def test_not_too_many(self):
        for _ in range(3):
            self.fail()
        self.assertEqual(len(mail.outbox), 1)
        for number in range(MAX_PER_HOUR + 5):
            self.fail(f"Other {number}")
        self.assertEqual(len(mail.outbox), MAX_PER_HOUR)

    def test_same_error_an_hour_later(self):
        with patch("common.alerts.monotonic", side_effect=[0, 3599, 3601]):
            for _ in range(3):
                self.fail()
        self.assertEqual(len(mail.outbox), 2)

    def test_warnings_and_no_address(self):
        self.logger.warning("Careful")
        with override_settings(ALERT_EMAIL=""):
            self.fail()
        wait()
        self.assertEqual(mail.outbox, [])

    def test_mail_server_down(self):
        with patch("common.alerts.send_mail", side_effect=OSError("down")), patch("sys.stderr"):
            self.fail()

    def test_crash_of_a_page(self):
        """With the real settings of logging."""
        handler = next(h for h in logging.getLogger().handlers if isinstance(h, AlertHandler))
        handler._sent.clear()
        self.addCleanup(handler._sent.clear)
        self.client.raise_request_exception = False
        with patch("outbox.views.is_stuck", side_effect=RuntimeError("secret")), \
                override_settings(EMAILS_IN_BACKGROUND=True), patch("sys.stderr"):
            self.assertEqual(self.client.get(reverse("health") + "?token=secret").status_code, 500)
        wait()
        self.assertEqual(mail.outbox[0].subject, "[Booking] RuntimeError, 500 at api/health/")
        self.assertNotIn("secret", mail.outbox[0].body)

    def test_command(self):
        with patch("sys.stdout"):
            call_command("send_alert", "booking-backup.service failed")
        self.assertEqual(mail.outbox[0].subject, "[Booking] booking-backup.service failed")
        with override_settings(ALERT_EMAIL=""), self.assertRaises(CommandError):
            call_command("send_alert", "x")


@override_settings(EMAILS_IN_BACKGROUND=True)
class HealthTests(TestCase):
    def health(self):
        with patch("sys.stderr"):
            res = self.client.get(reverse("health"))
        return res.status_code, res.data["status"]

    def test_emails_waiting(self):
        self.assertEqual(self.health(), (200, "ok"))
        for _ in range(2):
            queue_email("ann@example.com", "Hello", "Hello")
        self.assertEqual(self.health(), (200, "ok"))
        QueuedEmail.objects.update(created_at=timezone.now() - timedelta(minutes=11))
        self.assertEqual(self.health(), (503, "emails_waiting"))
        # One address that refuses emails is no reason to worry
        first = QueuedEmail.objects.first()
        QueuedEmail.objects.filter(pk=first.pk).update(
            attempts=3, next_attempt_at=timezone.now() + timedelta(hours=1))
        self.assertEqual(self.health(), (200, "ok"))


READY = {
    "FRONTEND_URL": "https://booking.test", "FRONTEND_CONFIRM_URL": "https://booking.test/c?token={token}",
    "FRONTEND_PASSWORD_RESET_URL": "https://booking.test/r?uid={uid}&token={token}",
    "EMAIL_BACKEND": "django.core.mail.backends.smtp.EmailBackend", "SMS_BACKEND": "users.sms.TwilioSMSBackend",
    "DEFAULT_FROM_EMAIL": "no-reply@booking.test", "NUM_PROXIES": 1, "ALERT_EMAIL": "office@booking.test",
    "COMPANY_REVIEW_EMAIL": "office@booking.test", "ALLOWED_HOSTS": ["booking.test"],
    "EMAIL_HOST": "smtp.booking.test", "EMAIL_HOST_USER": "booking", "EMAIL_HOST_PASSWORD": "x",
    "TWILIO_ACCOUNT_SID": "x", "TWILIO_AUTH_TOKEN": "x", "TWILIO_FROM_NUMBER": "+15005550006",
}


class DeployCheckTests(TestCase):
    def problems(self, **changes):
        with override_settings(**{**READY, **changes}):
            return [p for p in run_checks(include_deployment_checks=True) if str(p.id).startswith("booking.")]

    def test_settings(self):
        self.assertEqual(self.problems(), [])
        [problem] = self.problems(SMS_BACKEND="users.sms.ConsoleSMSBackend")
        self.assertIsInstance(problem, Error)
        self.assertIn("SMS_BACKEND", problem.msg)
        self.assertEqual(len(self.problems(ALERT_EMAIL="", FRONTEND_CONFIRM_URL="")), 2)

    def test_empty_values_and_those_of_the_example(self):
        for name, value in [
            ("TWILIO_ACCOUNT_SID", ""), ("TWILIO_AUTH_TOKEN", ""), ("TWILIO_FROM_NUMBER", ""),
            ("EMAIL_HOST", ""), ("EMAIL_HOST", "smtp.example.com"), ("ALERT_EMAIL", "office@example.com"),
            ("DEFAULT_FROM_EMAIL", ""),
        ]:
            with self.subTest(name, value=value):
                [problem] = self.problems(**{name: value})
                self.assertIsInstance(problem, Error)
                self.assertEqual(problem.id, f"booking.{name}")
        for name, value in [
            ("EMAIL_HOST", "localhost"), ("EMAIL_HOST_USER", ""), ("EMAIL_HOST_PASSWORD", ""),
            ("COMPANY_REVIEW_EMAIL", "office@example.com"),
        ]:
            with self.subTest(name, value=value):
                [problem] = self.problems(**{name: value})
                self.assertIsInstance(problem, Warning)

    def test_domain(self):
        for hosts in ([], ["localhost"], ["app.example.com"]):
            self.assertEqual([p.id for p in self.problems(ALLOWED_HOSTS=hosts)], ["booking.DJANGO_ALLOWED_HOSTS"])
        self.assertEqual(self.problems(ALLOWED_HOSTS=[".booking.test"]), [])

    def test_database_password(self):
        database = settings.DATABASES["default"]
        with patch.dict(database, {"PASSWORD": "", "HOST": "127.0.0.1"}):
            self.assertEqual([p.id for p in self.problems()], ["booking.DB_PASSWORD"])
        with patch.dict(database, {"PASSWORD": "", "HOST": ""}):
            self.assertEqual(self.problems(), [])
