from datetime import datetime, time
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.urls import reverse
from django.utils import timezone

from services.models import Service
from vendors.models import TimeOff, Vendor, WorkingHours
from vendors.services import close_vendor

from services.tests.test_services import ServiceTestCase

KYIV = ZoneInfo("Europe/Kyiv")
MONDAY = "2027-01-04"


class FreeTimesTestCase(ServiceTestCase):
    """It is Friday, 1 January 2027, 12:00 in Kyiv."""

    def setUp(self):
        super().setUp()
        self.set_now("2027-01-01T12:00")
        self.service = self.make(60, self.staff_member)

    def set_now(self, local):
        now = datetime.fromisoformat(local).replace(tzinfo=KYIV)
        patcher = patch("django.utils.timezone.now", return_value=now)
        patcher.start()
        self.addCleanup(patcher.stop)

    def make(self, minutes, *members, **extra):
        service = Service.objects.create(
            vendor=self.vendor, name="Cut", price=1, duration_minutes=minutes, **extra)
        service.providers.set(members)
        return service

    def work(self, weekday, start, end, member=None):
        WorkingHours.objects.create(member=member or self.staff_member, weekday=weekday,
                                    start_time=time.fromisoformat(start), end_time=time.fromisoformat(end))

    def off(self, start, end, member=None):
        starts_at, ends_at = (datetime.fromisoformat(v).replace(tzinfo=KYIV) for v in (start, end))
        TimeOff.objects.create(member=member or self.staff_member, starts_at=starts_at, ends_at=ends_at,
                               reason="Surgery")

    def get(self, date=MONDAY, service=None, vendor=None):
        self.client.force_authenticate(None)
        url = reverse("free-times", args=[(vendor or self.vendor).pk, (service or self.service).pk])
        return self.client.get(url, {"date": date} if date is not None else {})

    def times(self, date=MONDAY, service=None):
        res = self.get(date, service)
        self.assertEqual(res.status_code, 200, res.data)
        zone = ZoneInfo(Vendor.objects.get(pk=self.vendor.pk).timezone)
        return [datetime.fromisoformat(t["starts_at"]).astimezone(zone).strftime("%H:%M") for t in res.data]


class CalculationTests(FreeTimesTestCase):
    def test_the_whole_service_must_fit(self):
        self.work(0, "09:00", "10:30")
        self.assertEqual(self.times(), ["09:00", "09:15", "09:30"])
        self.assertEqual(self.times(service=self.make(90, self.staff_member)), ["09:00"])
        self.assertEqual(self.times(service=self.make(91, self.staff_member)), [])

    def test_day_off_and_lunch_break(self):
        self.work(0, "09:00", "10:00")
        self.work(0, "11:00", "12:00")
        self.assertEqual(self.times(), ["09:00", "11:00"])
        self.assertEqual(self.times("2027-01-05"), [])

    def test_hours_that_touch_are_one(self):
        self.work(0, "09:00", "09:30")
        self.work(0, "09:30", "10:00")
        self.assertEqual(self.times(), ["09:00"])

    def test_hours_not_on_a_quarter(self):
        self.work(0, "09:10", "10:20")
        self.assertEqual(self.times(), ["09:10", "09:15"])

    def test_time_off(self):
        self.work(0, "09:00", "13:00")
        self.off("2027-01-04T10:00", "2027-01-04T11:40")
        self.off("2027-01-04T10:30", "2027-01-04T11:00")  # inside the other one
        self.assertEqual(self.times(), ["09:00", "11:40", "11:45", "12:00"])
        self.off("2027-01-03T00:00", "2027-01-20T00:00")
        self.assertEqual(self.times(), [])

    def test_time_off_that_only_touches(self):
        self.work(0, "09:00", "10:00")
        self.off("2027-01-04T08:00", "2027-01-04T09:00")
        self.off("2027-01-04T10:00", "2027-01-04T11:00")
        self.assertEqual(self.times(), ["09:00"])

    def test_past_times(self):
        self.work(4, "11:00", "14:00")
        self.assertEqual(self.times("2027-01-01"), ["12:15", "12:30", "12:45", "13:00"])
        self.assertEqual(self.times("2026-12-25"), [])
        self.assertEqual(self.times("0001-01-01"), [])

    def test_past_midnight(self):
        self.work(0, "22:30", "00:00")
        self.assertEqual(self.times(), ["22:30", "22:45", "23:00"])
        self.work(1, "00:00", "01:00")
        self.assertEqual(self.times()[-2:], ["23:30", "23:45"])
        self.assertEqual(self.times("2027-01-05"), ["00:00"])
        self.off("2027-01-05T00:30", "2027-01-05T02:00")
        self.assertEqual(self.times()[-1], "23:30")

    def test_sunday_night_to_monday(self):
        self.work(6, "23:00", "00:00")
        self.work(0, "00:00", "00:30")
        self.assertEqual(self.times("2027-01-10"), ["23:00", "23:15", "23:30"])

    def test_days_when_the_clocks_change(self):
        """In Kyiv 03:00-04:00 does not exist on 28 March 2027 and comes twice on 31 October."""
        self.work(6, "02:00", "05:00")
        self.assertEqual(self.times("2027-03-21")[-1], "04:00")
        self.assertEqual(self.times("2027-03-28"),
                         ["02:00", "02:15", "02:30", "02:45", "04:00"])
        self.set_now("2027-10-30T12:00")
        self.assertEqual(len(self.times("2027-10-31")), 13)  # four hours of work

    def test_hours_skipped_by_the_clocks(self):
        self.work(6, "03:30", "04:00")
        self.assertEqual(self.times("2027-03-28", self.make(5, self.staff_member)), [])

    def test_day_is_in_the_time_zone_of_the_business(self):
        Vendor.objects.filter(pk=self.vendor.pk).update(timezone="Pacific/Auckland")
        self.work(0, "09:00", "10:00")
        self.assertEqual(self.times(), ["09:00"])
        self.assertEqual(self.get().data[0]["starts_at"], "2027-01-03T20:00:00Z")


class PeopleTests(FreeTimesTestCase):
    def test_who_is_free(self):
        self.service.providers.add(self.owner_member)
        self.work(0, "09:00", "10:00")
        self.work(0, "09:00", "10:15", self.owner_member)
        self.work(0, "09:00", "18:00", self.admin_member)  # does not provide it
        both, owner = self.get().data
        self.assertCountEqual(both["provider_ids"], [str(self.staff_member.pk), str(self.owner_member.pk)])
        self.assertEqual(owner["provider_ids"], [str(self.owner_member.pk)])

    def test_people_who_cannot_be_booked(self):
        self.work(0, "09:00", "10:00")
        self.staff_member.suspended_at = timezone.now()
        self.staff_member.save()
        self.assertEqual(self.times(), [])
        self.staff_member.suspended_at = None
        self.staff_member.save()
        self.assertEqual(self.times(), ["09:00"])
        self.staff.is_active = False
        self.staff.save()
        self.assertEqual(self.times(), [])


class AccessTests(FreeTimesTestCase):
    def test_only_public_fields(self):
        self.work(0, "09:00", "12:00")
        self.off("2027-01-04T10:00", "2027-01-04T11:00")
        res = self.get()
        self.assertEqual({key for t in res.data for key in t}, {"starts_at", "provider_ids"})
        self.assertNotIn("Surgery", res.content.decode())

    def test_date(self):
        for date in (None, "", "x", "2027-02-30", "2027-04-02", "9999-12-31"):
            with self.subTest(date=date):
                res = self.get(date)
                self.assertEqual((res.status_code, list(res.data)), (400, ["date"]))
        self.assertEqual(self.get("2027-04-01").status_code, 200)  # 90 days ahead

    def test_not_found(self):
        other = Vendor.objects.create(name="Other", timezone="UTC", currency="USD")
        self.assertEqual(self.get(vendor=other).status_code, 404)
        self.assertEqual(self.get(service=self.make(60, is_hidden=True)).status_code, 404)
        close_vendor(self.vendor)
        self.assertEqual(self.get().status_code, 404)

    def test_does_not_query_per_person(self):
        self.client.force_authenticate(None)
        url = reverse("free-times", args=[self.vendor.pk, self.service.pk])
        self.service.providers.set([self.staff_member, self.owner_member, self.admin_member])
        for member in self.service.providers.all():
            self.work(0, "09:00", "18:00", member)
        with self.assertNumQueries(5):  # service, people, hours, time off, bookings
            self.client.get(url, {"date": MONDAY})
