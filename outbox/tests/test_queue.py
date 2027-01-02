from datetime import timedelta
from io import StringIO
from smtplib import SMTPRecipientsRefused, SMTPServerDisconnected
from unittest.mock import patch

from django.core import mail
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone

from bookings.tests.test_emails import EmailTestCase
from bookings.tests.test_free_times import KYIV
from outbox.models import QueuedEmail
from outbox.services import queue_email, send_queued_emails
from users.services import delete_account


@override_settings(EMAILS_IN_BACKGROUND=True)
class QueueTests(EmailTestCase):
    def setUp(self):
        super().setUp()
        for to in ("a", "b", "a"):
            queue_email(f"{to}@x.test", f"Subject {QueuedEmail.objects.count()}", "Text")

    def sending(self, *results):
        """The answers of the mail server, one for each email."""
        return patch("django.core.mail.backends.locmem.EmailBackend.send_messages", side_effect=results)

    def later(self, **time):
        now = timezone.now() + timedelta(**time)
        self.set_now(now.astimezone(KYIV).strftime("%Y-%m-%dT%H:%M:%S"))

    def waiting(self):
        return [(e.to[0], e.attempts) for e in QueuedEmail.objects.all()]

    def test_sent_once(self):
        self.assertEqual(send_queued_emails(), 3)
        self.assertEqual(send_queued_emails(), 0)
        self.assertEqual([m.subject for m in mail.outbox], ["Subject 0", "Subject 1", "Subject 2"])
        self.assertFalse(QueuedEmail.objects.exists())

    def test_server_cannot_be_reached(self):
        with patch("django.core.mail.backends.locmem.EmailBackend.open", side_effect=TimeoutError, create=True):
            self.assertRaises(TimeoutError, send_queued_emails)
        self.assertEqual(self.waiting(), [("a", 0), ("b", 0), ("a", 0)])
        self.assertEqual(send_queued_emails(), 3)

    def test_server_fails_while_sending(self):
        with self.sending(SMTPServerDisconnected()):
            self.assertRaises(SMTPServerDisconnected, send_queued_emails)
        self.assertEqual(self.waiting(), [("a", 1), ("b", 0), ("a", 0)])
        self.assertEqual(send_queued_emails(), 1)  # the next one is not held up

    def test_one_address_is_refused(self):
        refused = SMTPRecipientsRefused({"a@x.test": (450, b"Try later")})
        with self.sending(refused, 1):
            self.assertEqual(send_queued_emails(), 1)
        self.assertEqual(self.waiting(), [("a", 1), ("a", 0)])
        self.assertEqual(send_queued_emails(), 0)  # not yet, and the second one does not overtake
        self.later(minutes=2)
        self.assertEqual(send_queued_emails(), 2)
        self.assertEqual([m.subject for m in mail.outbox], ["Subject 0", "Subject 2"])

    def test_gives_up(self):
        self.later(days=3)
        with self.assertLogs("outbox.services", "ERROR") as logs:
            self.assertEqual(send_queued_emails(), 0)
        self.assertNotIn("x.test", str(logs.output))
        self.assertFalse(QueuedEmail.objects.exists())

    def test_broken_email_does_not_block_others(self):
        QueuedEmail.objects.filter(subject="Subject 0").update(subject="Two\nlines")
        with self.sending(ValueError, 1, 1), self.assertLogs("outbox.services", "ERROR"):
            self.assertEqual(send_queued_emails(), 2)
        self.assertFalse(QueuedEmail.objects.exists())

    def test_deleted_account(self):
        """An address that was erased does not stay in the queue."""
        self.booked()
        self.assertTrue(QueuedEmail.objects.filter(to=self.customer.email).exists())
        address = self.customer.email
        delete_account(self.customer)
        self.assertFalse(QueuedEmail.objects.filter(to=address).exists())

    def test_command(self):
        self.booked("10:00")
        self.set_now("2027-01-03T11:00")
        QueuedEmail.objects.all().delete()
        out = StringIO()
        call_command("send_emails", stdout=out)
        self.assertEqual(out.getvalue(), "Sent: 1\n")
        self.assertTrue(mail.outbox[-1].subject.startswith("Reminder"))

    def test_urgent_ones_go_first(self):
        queue_email("a@x.test", "Code", "Text", urgent=True)
        send_queued_emails()
        self.assertEqual([m.subject for m in mail.outbox], ["Code", "Subject 0", "Subject 1", "Subject 2"])

    def test_urgent_ones_do_not_wait_for_others(self):
        QueuedEmail.objects.update(next_attempt_at=timezone.now() + timedelta(hours=1))
        queue_email("a@x.test", "Code", "Text", urgent=True)
        self.assertEqual(send_queued_emails(), 1)

    def test_only_the_latest(self):
        for body in ("old", "new"):
            queue_email("a@x.test", "Code", body, only_latest=True)
        self.assertEqual(QueuedEmail.objects.get(subject="Code").body, "new")
        self.assertEqual(QueuedEmail.objects.count(), 4)

    def test_sent_at_once_in_development(self):
        with self.settings(EMAILS_IN_BACKGROUND=False), self.captureOnCommitCallbacks(execute=True):
            queue_email("c@x.test", "Now", "Text")
        self.assertIn("Now", [m.subject for m in mail.outbox])

    def test_error_in_another_app_does_not_stop_the_emails(self):
        with patch("bookings.receivers.queue_reminders", side_effect=ValueError), self.assertLogs("django", "ERROR"):
            call_command("send_emails", stdout=StringIO())
        self.assertEqual(len(mail.outbox), 3)
