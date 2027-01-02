from unittest.mock import patch

from django.core import mail
from django.urls import reverse

from bookings.models import Booking
from users.services import delete_account
from vendors.models import Vendor
from vendors.services import close_vendor

from .test_bookings import BookingTestCase


class EmailTests(BookingTestCase):
    def setUp(self):
        super().setUp()
        Vendor.objects.filter(pk=self.vendor.pk).update(phone_number="+380441112233", email="hi@salon.test", address="Khreshchatyk 1")

    def sent(self, action, *args, **kwargs) -> dict:
        """{address: email} of what `action` sent."""
        mail.outbox.clear()
        with self.captureOnCommitCallbacks(execute=True):
            result = action(*args, **kwargs)
        self.assertLess(getattr(result, "status_code", 200), 300, getattr(result, "data", None))
        emails = {message.to[0]: message for message in mail.outbox}
        self.assertEqual(len(emails), len(mail.outbox))
        return emails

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
        mail.outbox.clear()
        with self.captureOnCommitCallbacks(execute=True):
            self.assertRefused(self.book(), "not_free")
        self.assertEqual(mail.outbox, [])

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

    def test_mail_failure_does_not_undo_the_booking(self):
        with patch("bookings.emails.send_mail", side_effect=OSError) as send, self.assertLogs("django"):
            with self.captureOnCommitCallbacks(execute=True):
                booking = self.booked()
        self.assertEqual(send.call_count, 2)  # the second one is tried as well
        self.assertEqual(booking.status, "confirmed")
