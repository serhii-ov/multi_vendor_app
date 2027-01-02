"""Changes around a booking: nobody is surprised by them."""

from datetime import timedelta
from threading import Event, Thread
from time import sleep

from django.contrib.admin.models import LogEntry
from django.db import connection, transaction
from django.test import TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from bookings.models import Booking
from bookings.services import create_booking
from complaints.tests import PlatformTestCase
from services.models import Service
from users.services import delete_account
from vendors.models import Vendor, VendorMember
from vendors.services import VendorError, add_time_off
from vendors.tests.test_vendors import make_user

DAY = "2027-01-11"


class TimeZoneTests(PlatformTestCase):
    def change(self, zone):
        self.client.force_authenticate(self.owner)
        return self.client.patch(
            reverse("vendors:detail", args=[self.vendor.pk]), {"timezone": zone, "name": "New"}, format="json")

    def test_not_with_future_bookings(self):
        booking = self.booked(day=DAY)
        res = self.change("Asia/Tokyo")
        self.assertRefused(res, "has_bookings")
        self.assertIn("(1)", res.data["detail"])
        self.vendor.refresh_from_db()
        self.assertEqual((self.vendor.timezone, self.vendor.name), ("Europe/Kyiv", "Salon"))
        self.cancel(booking)
        self.assertEqual(self.change("Asia/Tokyo").status_code, 200)

    def test_zone_with_the_same_time(self):
        self.booked(day=DAY)
        self.assertEqual(self.change("Europe/Bucharest").status_code, 200)

    def test_in_the_admin_site(self):
        self.booked(day=DAY)
        self.assertContains(self.admin_post(self.vendor, timezone="Asia/Tokyo"), "The time zone cannot change")
        self.saved(self.vendor, name="New")
        self.assertEqual((self.vendor.timezone, self.vendor.name), ("Europe/Kyiv", "New"))


@override_settings(FRONTEND_URL="https://site.test")
class WorkTimeTests(PlatformTestCase):
    """Monday, 10:00-11:00 with the staff member, who works from 9:00 to 12:00."""

    def setUp(self):
        super().setUp()
        self.booking = self.booked(day=DAY)

    def save(self, name, data, user=None, member=None):
        self.client.force_authenticate(user or self.staff)
        url = reverse(f"vendors:{name}", args=[self.vendor.pk, (member or self.staff_member).pk])
        send = self.client.post if name == "time-off" else self.client.put
        self.res = send(url, data, format="json")
        return self.res

    def time_off(self, start="09:00", end="12:00", **kwargs):
        return self.save("time-off", {
            "starts_at": f"{DAY}T{start}:00+02:00", "ends_at": f"{DAY}T{end}:00+02:00"}, **kwargs)

    def hours(self, start, end, weekday=0):
        return self.save("working-hours", {
            "intervals": [{"weekday": weekday, "start_time": start, "end_time": end}]})

    def test_time_off(self):
        emails = self.sent(self.time_off)
        self.assertEqual(self.res.data["affected_bookings"], 1)
        self.assertEqual(list(emails), [self.owner.email])
        body = emails[self.owner.email].body
        for text in ("1 booking with them no longer fits:", "- 11 January 2027, 10:00, Cut",
                     f"https://site.test/businesses/{self.vendor.pk}/bookings"):
            self.assertIn(text, body)
        self.assertNotIn(self.customer.first_name, body)
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.status, "confirmed")

    def test_new_hours(self):
        self.assertEqual(self.sent(self.hours, "09:00", "11:00"), {})
        self.assertEqual(self.res.data["affected_bookings"], 0)
        self.assertEqual(list(self.sent(self.hours, "10:30", "18:00")), [self.owner.email])
        self.assertEqual(self.sent(self.hours, "10:45", "18:00"), {})  # the owner knows already
        self.assertEqual(self.res.data["affected_bookings"], 1)

    def test_what_does_not_matter(self):
        self.assertEqual(self.sent(self.time_off, "11:00", "12:00"), {})
        self.cancel(self.booking)
        self.assertEqual(self.sent(self.time_off), {})
        self.assertEqual(self.res.data["affected_bookings"], 0)

    def test_owner_sees_it_on_the_page_only(self):
        owner = VendorMember.objects.get(user=self.owner, vendor=self.vendor)
        Booking.objects.update(provider=self.owner)
        owner.working_hours.create(weekday=0, start_time="09:00", end_time="12:00")
        self.assertEqual(self.sent(self.time_off, user=self.owner, member=owner), {})
        self.assertEqual(self.res.data["affected_bookings"], 1)

    def test_in_the_admin_site(self):
        emails = self.sent(self.saved, self.staff_member, **{
            "working_hours-0-start_time": "11:00", "working_hours-0-end_time": "12:00"})
        self.assertEqual(list(emails), [self.owner.email])


class AdminLogTests(PlatformTestCase):
    def test_deleted_account(self):
        root = make_user("root", is_staff=True, is_superuser=True)
        email = self.customer.email
        other = make_user("big-" + email.split("@")[0])
        LogEntry.objects.log_actions(root.pk, [self.customer, other], 2, change_message="")
        LogEntry.objects.log_actions(
            root.pk, [self.vendor], 2,
            change_message=[{"added": {"name": "vendor member", "object": f"{email} - Salon (staff)"}}])
        delete_account(self.customer)
        names = set(LogEntry.objects.values_list("object_repr", flat=True))
        self.assertEqual(names, {"Deleted user", other.email, "Salon"})
        message = LogEntry.objects.get(object_repr="Salon").change_message
        self.assertIn("Deleted user - Salon (staff)", message)
        self.assertNotIn(email, message)


class SimultaneousTests(TransactionTestCase):
    def test_booked_while_time_off_is_saved(self):
        """The booking waits for the time off, and then the time is not free."""
        vendor = Vendor.objects.create(name="Salon", timezone="UTC", currency="USD")
        VendorMember.objects.create(vendor=vendor, user=make_user("boss"), role="owner")
        member = VendorMember.objects.create(vendor=vendor, user=make_user("person"))
        for weekday in range(7):
            member.working_hours.create(weekday=weekday, start_time="08:00", end_time="20:00")
        service = Service.objects.create(vendor=vendor, name="Cut", price=1, duration_minutes=60)
        service.providers.add(member)
        customer = make_user("customer")
        start = (timezone.now() + timedelta(days=3)).replace(hour=10, minute=0, second=0, microsecond=0)
        saved, result = Event(), []

        def book():
            saved.wait(5)
            try:
                create_booking(customer, service, start)
                result.append("booked")
            except VendorError as error:
                result.append(error.code)
            finally:
                connection.close()

        thread = Thread(target=book)
        thread.start()
        with transaction.atomic():
            add_time_off(member, starts_at=start, ends_at=start + timedelta(hours=1))
            saved.set()
            sleep(0.5)
            self.assertEqual(result, [])
        thread.join()
        self.assertEqual(result, ["not_free"])
