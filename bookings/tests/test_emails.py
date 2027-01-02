from datetime import timedelta
from io import StringIO
from smtplib import SMTPRecipientsRefused, SMTPServerDisconnected
from unittest.mock import patch

from django.core import mail
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from bookings.mail_queue import queue_email, send_queued_emails
from bookings.models import Booking, QueuedEmail
from bookings.services import queue_reminders
from users.services import delete_account
from vendors.models import Vendor
from vendors.services import close_vendor

from .test_bookings import BookingTestCase
from .test_free_times import KYIV


class EmailTestCase(BookingTestCase):
    def setUp(self):
        super().setUp()
        Vendor.objects.filter(pk=self.vendor.pk).update(phone_number="+380441112233", email="hi@salon.test", address="Khreshchatyk 1")

    def sent(self, action, *args, **kwargs) -> dict:
        """{address: email} of what `action` sent."""
        mail.outbox.clear()
        QueuedEmail.objects.all().delete()  # from what happened before
        with self.captureOnCommitCallbacks(execute=True):
            result = action(*args, **kwargs)
        send_queued_emails()
        self.assertLess(getattr(result, "status_code", 200), 300, getattr(result, "data", None))
        emails = {message.to[0]: message for message in mail.outbox}
        self.assertEqual(len(emails), len(mail.outbox))
        return emails

    def move(self, booking, clock, user=None, day="2027-01-04", **data):
        self.client.force_authenticate(user or self.customer)
        url = reverse("vendor-booking-time", args=[self.vendor.pk, booking.pk]) if user else reverse(
            "my-booking-time", args=[booking.pk])
        return self.client.put(url, {"starts_at": f"{day}T{clock}:00+02:00", **data}, format="json")


class EmailTests(EmailTestCase):
    def test_new_booking(self):
        emails = self.sent(self.book)
        self.assertEqual(set(emails), {self.customer.email, self.staff.email})
        mine = emails[self.customer.email]
        self.assertEqual(mine.subject, "Booking confirmed: Cut, 4 January 2027, 10:00")
        for text in ("Hi Stranger,", "Salon", "Monday, 4 January 2027, 10:00 (time zone: Europe/Kyiv)",
                     "With: Staff Doe", "Price: 1.00 UAH", "Address: Khreshchatyk 1", "+380441112233", "hi@salon.test", '"My bookings"'):
            self.assertIn(text, mine.body)
        self.assertNotIn(self.staff.email, mine.body)
        staffs = emails[self.staff.email]
        self.assertEqual(staffs.subject, "New booking: Cut, 4 January 2027, 10:00")
        self.assertIn("Stranger Doe has booked you at Salon.", staffs.body)
        # Shown in the app only as long as it is needed
        self.assertNotIn(self.customer.phone_number, staffs.body)
        self.assertNotIn(self.customer.email, staffs.body)

    def test_nothing_is_sent_if_not_booked(self):
        self.booked()
        QueuedEmail.objects.all().delete()
        with self.captureOnCommitCallbacks(execute=True):
            self.assertRefused(self.book(), "not_free")
        self.assertFalse(QueuedEmail.objects.exists())

    def test_cancelled_by_the_customer(self):
        emails = self.sent(self.cancel, self.booked())
        self.assertEqual(list(emails), [self.staff.email])
        email = emails[self.staff.email]
        self.assertEqual(email.subject, "Booking cancelled: Cut, 4 January 2027, 10:00")
        self.assertIn("Stranger Doe has cancelled the booking with you at Salon.", email.body)

    def test_cancelled_by_the_business(self):
        emails = self.sent(self.set_status, self.booked(), "cancelled", self.admin)
        self.assertEqual(set(emails), {self.customer.email, self.staff.email})
        self.assertIn("Salon has cancelled your booking.", emails[self.customer.email].body)
        self.assertIn("+380441112233", emails[self.customer.email].body)
        self.assertIn("Salon has cancelled the booking of Stranger Doe", emails[self.staff.email].body)
        # Who cancels their own booking knows it already
        emails = self.sent(self.set_status, self.booked(), "cancelled", self.staff)
        self.assertEqual(list(emails), [self.customer.email])

    def test_entered_by_the_business(self):
        def enter(user, clock):
            self.client.force_authenticate(user)
            return self.client.post(reverse("vendor-bookings", args=[self.vendor.pk]), {
                "service_id": self.service.pk, "starts_at": f"2027-01-04T{clock}:00+02:00",
                "customer_name": "Olha Call", "customer_phone": "+380509990001"}, format="json")

        emails = self.sent(enter, self.owner, "10:00")
        self.assertEqual(list(emails), [self.staff.email])
        self.assertIn("Salon has entered a booking with you for Olha Call.", emails[self.staff.email].body)
        self.assertEqual(self.sent(enter, self.staff, "11:00"), {})
        emails = self.sent(self.set_status, Booking.objects.first(), "cancelled")
        self.assertEqual(list(emails), [self.staff.email])

    def test_moved(self):
        booking = self.booked("10:00")
        emails = self.sent(self.move, booking, "11:00")
        self.assertEqual(set(emails), {self.customer.email, self.staff.email})
        self.assertEqual(emails[self.customer.email].subject, "Booking moved: Cut, 4 January 2027, 11:00")
        self.assertIn("Your booking at Salon of 4 January 2027, 10:00 has been moved.", emails[self.customer.email].body)
        self.assertIn("Stranger Doe has moved the booking with you at Salon. It was on 4 January 2027, 10:00.",
                      emails[self.staff.email].body)
        emails = self.sent(self.move, booking, "09:00", self.staff)
        self.assertEqual(list(emails), [self.customer.email])
        self.assertIn("Salon has moved your booking of 4 January 2027, 11:00.", emails[self.customer.email].body)
        self.assertIn("Monday, 4 January 2027, 09:00", emails[self.customer.email].body)

    def test_moved_to_someone_else(self):
        self.service.providers.add(self.owner_member)
        self.work(0, "09:00", "12:00", self.owner_member)
        booking = self.booked("10:00", provider_id=self.staff_member.pk)
        emails = self.sent(self.move, booking, "11:00", self.admin, provider_id=self.owner_member.pk)
        self.assertEqual(set(emails), {self.customer.email, self.staff.email, self.owner.email})
        self.assertIn("The booking of Stranger Doe at Salon is now with you.", emails[self.owner.email].body)
        old = emails[self.staff.email]
        self.assertEqual(old.subject, "Booking no longer with you: Cut, 4 January 2027, 10:00")
        self.assertIn("Monday, 4 January 2027, 10:00", old.body)
        self.assertNotIn("11:00", old.body)

    def test_moved_for_a_guest(self):
        booking = self.booked("10:00")
        Booking.objects.filter(pk=booking.pk).update(customer=None, guest_name="Olha Call")
        emails = self.sent(self.move, booking, "11:00", self.owner)
        self.assertEqual(list(emails), [self.staff.email])
        self.assertIn("Salon has moved the booking of Olha Call with you.", emails[self.staff.email].body)

    def test_completed_sends_nothing(self):
        booking = self.booked()
        self.set_now("2027-01-04T12:00")
        self.assertEqual(self.sent(self.set_status, booking, "completed"), {})

    def test_closed_business(self):
        self.booked()
        emails = self.sent(close_vendor, self.vendor)
        self.assertEqual(set(emails), {self.customer.email, self.staff.email})
        for email in emails.values():
            self.assertIn("Salon has closed", email.body)
            self.assertNotIn("choose another time", email.body)

    def test_deleted_accounts(self):
        """The names are still known, and nothing is sent to an address that is erased."""
        self.booked()
        emails = self.sent(delete_account, self.customer)
        self.assertEqual(list(emails), [self.staff.email])
        self.assertIn("Stranger Doe has cancelled", emails[self.staff.email].body)

        self.booked(user=self.admin)
        emails = self.sent(delete_account, self.staff)
        self.assertEqual(list(emails), [self.admin.email])
        self.assertIn("Salon has cancelled your booking.", emails[self.admin.email].body)

    def test_names_are_not_escaped(self):
        Vendor.objects.filter(pk=self.vendor.pk).update(name="Tom & Jerry's")
        for email in self.sent(self.book).values():
            self.assertIn("Tom & Jerry's", email.body)

    def test_links(self):
        with self.settings(FRONTEND_URL="https://site.test"):
            emails = self.sent(self.book)
            self.assertIn("\nhttps://site.test/bookings\n", emails[self.customer.email].body)
            self.assertIn(f"\nhttps://site.test/businesses/{self.vendor.pk}/bookings\n", emails[self.staff.email].body)
            emails = self.sent(self.set_status, Booking.objects.get(), "cancelled")
            self.assertIn(f"\nhttps://site.test/b/{self.vendor.pk}\n", emails[self.customer.email].body)
        with self.settings(FRONTEND_URL=""):
            self.assertNotIn("http", self.sent(self.book)[self.customer.email].body)

    def test_only_the_person_changes(self):
        self.service.providers.add(self.owner_member)
        self.work(0, "09:00", "12:00", self.owner_member)
        booking = self.booked("10:00", provider_id=self.staff_member.pk)
        email = self.sent(self.move, booking, "10:00", self.admin, provider_id=self.owner_member.pk)[self.customer.email]
        self.assertEqual(email.subject, "Booking changed: Cut, 4 January 2027, 10:00")
        self.assertIn("Your booking at Salon is now with Owner Doe. The time has not changed.", email.body)


class ReminderTests(EmailTestCase):
    """The booking is on Monday 4 January at 10:00, now it is Friday at 12:00."""

    def remind(self, now):
        self.set_now(now)
        return self.sent(queue_reminders)

    def test_a_day_before(self):
        self.booked("10:00")
        self.assertEqual(self.remind("2027-01-03T09:59"), {})
        emails = self.remind("2027-01-03T10:00")
        self.assertEqual(list(emails), [self.customer.email])
        email = emails[self.customer.email]
        self.assertEqual(email.subject, "Reminder: Cut, 4 January 2027, 10:00")
        for text in ("This is a reminder of your booking at Salon.", "With: Staff Doe", "Khreshchatyk 1", "/bookings"):
            self.assertIn(text, email.body)
        self.assertEqual(self.remind("2027-01-03T10:01"), {})  # only once

    def test_booked_shortly_before(self):
        self.set_now("2027-01-03T09:00")
        self.booked("10:00")
        self.assertEqual(self.remind("2027-01-03T12:00"), {})

    def test_moved(self):
        booking = self.booked("10:00")
        self.assertEqual(len(self.remind("2027-01-03T10:00")), 1)
        self.sent(self.move, booking, "10:00", day="2027-01-11")
        self.assertEqual(self.remind("2027-01-04T10:00"), {})
        email = self.remind("2027-01-10T10:00")[self.customer.email]
        self.assertIn("11 January 2027, 10:00", email.body)

    def test_moved_to_a_time_soon(self):
        booking = self.booked("10:00", day="2027-01-11")
        self.set_now("2027-01-04T07:00")
        self.sent(self.move, booking, "11:00")
        self.assertEqual(self.remind("2027-01-10T10:00"), {})

    def test_no_reminder(self):
        self.sent(self.cancel, self.booked("10:00"))
        guest = self.booked("10:00")
        Booking.objects.filter(pk=guest.pk).update(customer=None, guest_name="Olha Call", remind_at=None)
        self.sent(self.move, guest, "11:00", self.owner)
        self.assertIsNone(Booking.objects.get(pk=guest.pk).remind_at)
        self.assertEqual(self.remind("2027-01-03T12:00"), {})

    def test_too_late(self):
        """The command was not running, or the mail server failed, until the booking began."""
        self.booked("10:00")
        self.assertEqual(self.remind("2027-01-04T10:00"), {})
        self.booked("10:00", day="2027-01-11")
        self.set_now("2027-01-10T10:00")
        QueuedEmail.objects.all().delete()
        self.assertEqual(queue_reminders(), 1)
        self.set_now("2027-01-11T10:00")
        mail.outbox.clear()
        with self.assertLogs("bookings.mail_queue", "ERROR"):
            self.assertEqual(send_queued_emails(), 0)
        self.assertEqual((mail.outbox, QueuedEmail.objects.count()), ([], 0))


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
        with self.assertLogs("bookings.mail_queue", "ERROR") as logs:
            self.assertEqual(send_queued_emails(), 0)
        self.assertNotIn("x.test", str(logs.output))
        self.assertFalse(QueuedEmail.objects.exists())

    def test_broken_email_does_not_block_others(self):
        QueuedEmail.objects.filter(subject="Subject 0").update(subject="Two\nlines")
        with self.sending(ValueError, 1, 1), self.assertLogs("bookings.mail_queue", "ERROR"):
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
