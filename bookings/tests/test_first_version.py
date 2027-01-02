"""Customers book 2 hours ahead, and a business sees its day."""

from datetime import datetime, timedelta, timezone as dt_timezone

from django.urls import reverse

from bookings.models import Booking
from vendors.tests.test_vendors import make_user

from .test_bookings import BookingTestCase
from .test_free_times import KYIV, MONDAY


class NoticeTests(BookingTestCase):
    """The staff member works on Mondays, 09:00-12:00, and "Cut" takes an hour."""

    def team_times(self, user=None):
        self.client.force_authenticate(user or self.staff)
        return self.client.get(
            reverse("vendor-free-times", args=[self.vendor.pk, self.service.pk]), {"date": MONDAY})

    def test_times(self):
        self.set_now(f"{MONDAY}T08:00")
        self.assertEqual(self.times()[0], "10:00")
        self.assertEqual(len(self.team_times().data), len(self.times()) + 4)
        self.set_now(f"{MONDAY}T08:01")
        self.assertEqual(self.times()[0], "10:15")

    def test_book(self):
        self.set_now(f"{MONDAY}T08:01")
        res = self.book("10:00")
        self.assertRefused(res, "too_soon")
        self.assertIn("2 hours", res.data["detail"])
        self.assertRefused(self.book("08:00"), "not_free")
        self.booked("10:15")

    def test_business_can_book_at_once(self):
        self.set_now(f"{MONDAY}T09:55")
        self.client.force_authenticate(self.staff)
        res = self.client.post(reverse("vendor-bookings", args=[self.vendor.pk]), {
            "service_id": self.service.pk, "customer_name": "Walk In",
            "starts_at": datetime.fromisoformat(f"{MONDAY}T10:00").replace(tzinfo=KYIV).isoformat(),
        }, format="json")
        self.assertEqual(res.status_code, 201, res.data)

    def test_move(self):
        booking = self.booked("11:00")
        self.set_now(f"{MONDAY}T08:30")
        new = {"starts_at": f"{MONDAY}T10:00:00+02:00"}
        url = reverse("my-booking-time", args=[booking.pk])
        self.client.force_authenticate(self.customer)
        self.assertEqual(
            [t["starts_at"][11:16] for t in self.client.get(url, {"date": MONDAY}).data], ["08:30", "08:45"])
        self.assertRefused(self.client.put(url, new, format="json"), "too_soon")
        self.client.force_authenticate(self.staff)
        url = reverse("vendor-booking-time", args=[self.vendor.pk, booking.pk])
        self.assertEqual(self.client.put(url, new, format="json").status_code, 200)

    def test_next_free_day(self):
        self.set_now(f"{MONDAY}T09:30")
        args = [self.vendor.pk, self.service.pk]
        self.client.force_authenticate(self.staff)
        for name, day in (("next-free-day", "2027-01-11"), ("vendor-next-free-day", MONDAY)):
            res = self.client.get(reverse(name, args=args), {"after": "2027-01-03"})
            self.assertEqual(str(res.data["date"]), day)

    def test_only_the_team_sees_its_times(self):
        self.assertEqual(self.team_times(self.customer).status_code, 404)
        self.client.force_authenticate(None)
        url = reverse("vendor-free-times", args=[self.vendor.pk, self.service.pk])
        self.assertEqual(self.client.get(url, {"date": MONDAY}).status_code, 401)


class DayTests(BookingTestCase):
    def day(self, user=None, date=MONDAY, **query):
        self.client.force_authenticate(user or self.owner)
        return self.client.get(
            reverse("vendor-day", args=[self.vendor.pk]), {"date": date, **query})

    def test_all_of_one_day(self):
        late, early = self.booked("11:00"), self.booked("09:00")
        self.cancel(self.booked("10:00"))
        self.booked("09:00", day="2027-01-11")
        self.assertEqual([b["id"] for b in self.day().data], [str(early.pk), str(late.pk)])
        self.set_now(f"{MONDAY}T18:00")
        self.set_status(early, "completed")
        self.assertEqual([b["status"] for b in self.day().data], ["completed", "confirmed"])
        self.assertEqual(self.day(date="2027-01-05").data, [])

    def test_a_day_on_the_clocks_of_the_business(self):
        booking = self.booked()
        start = datetime(2027, 1, 4, 21, 30, tzinfo=dt_timezone.utc)  # 23:30 to 00:30 in Kyiv
        Booking.objects.update(
            starts_at=start, ends_at=start + timedelta(hours=1), blocked_until=start + timedelta(hours=1))
        for date, count in ((MONDAY, 1), ("2027-01-05", 1), ("2027-01-06", 0), ("2027-01-03", 0)):
            self.assertEqual(len(self.day(date=date).data), count, date)
        Booking.objects.filter(pk=booking.pk).update(ends_at=start + timedelta(minutes=30))
        self.assertEqual(self.day(date="2027-01-05").data, [])

    def test_who_sees_what(self):
        self.booked()
        self.assertEqual(len(self.day(provider_id=self.staff_member.pk).data), 1)
        owner = self.vendor.memberships.get(user=self.owner)
        self.assertEqual(self.day(provider_id=owner.pk).data, [])
        self.assertEqual(len(self.day(self.staff).data), 1)
        Booking.objects.update(provider=self.owner)
        self.assertEqual(self.day(self.staff).data, [])
        self.assertEqual(self.day(self.staff, provider_id=owner.pk).data, [])
        self.assertEqual(self.day(make_user("outsider")).status_code, 404)

    def test_wrong_input(self):
        for date in ("", "0001-01-01", "9999-12-31", "2027-02-30"):
            self.assertEqual(self.day(date=date).status_code, 400, date)
        self.assertEqual(self.day(provider_id="x").status_code, 400)
