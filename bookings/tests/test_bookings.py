from datetime import datetime, timedelta, timezone as dt_timezone
from threading import Barrier, Thread

from django.db import IntegrityError, connection, transaction
from django.test import TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from bookings.models import Booking
from bookings.services import create_booking
from services.models import Service
from users.services import delete_account, export_account
from vendors.models import TimeOff, Vendor, VendorMember
from vendors.services import VendorError, apply_retention_rules, close_vendor, update_vendor
from vendors.tests.test_vendors import make_user

from .test_free_times import KYIV, MONDAY, FreeTimesTestCase


class BookingTestCase(FreeTimesTestCase):
    """The stranger is the customer. The staff member works on Mondays, 09:00-12:00."""

    def setUp(self):
        super().setUp()
        self.customer = self.stranger
        self.customer.phone_number = "+380507770001"
        self.customer.save()
        self.work(0, "09:00", "12:00")

    def book(self, clock="10:00", user=None, service=None, day=MONDAY, **data):
        self.client.force_authenticate(user or self.customer)
        starts_at = datetime.fromisoformat(f"{day}T{clock}").replace(tzinfo=KYIV)
        return self.client.post(reverse("my-bookings"), {
            "service_id": (service or self.service).pk, "starts_at": starts_at.isoformat(), **data,
        }, format="json")

    def booked(self, *args, **kwargs) -> Booking:
        res = self.book(*args, **kwargs)
        self.assertEqual(res.status_code, 201, res.data)
        return Booking.objects.get(pk=res.data["id"])

    def mine(self, user=None, when="upcoming"):
        self.client.force_authenticate(user or self.customer)
        return self.client.get(reverse("my-bookings"), {"when": when}).data["results"]

    def cancel(self, booking, user=None):
        self.client.force_authenticate(user or self.customer)
        return self.client.post(reverse("my-booking-cancel", args=[booking.pk]))

    def listed(self, user, when="upcoming"):
        self.client.force_authenticate(user)
        return self.client.get(reverse("vendor-bookings", args=[self.vendor.pk]), {"when": when})

    def set_status(self, booking, status, user=None, vendor=None):
        self.client.force_authenticate(user or self.owner)
        url = reverse("vendor-booking-status", args=[(vendor or self.vendor).pk, booking.pk])
        return self.client.put(url, {"status": status}, format="json")

    def assertRefused(self, res, code):
        self.assertEqual((res.status_code, res.data.get("code")), (409, code), res.data)


class CreateTests(BookingTestCase):
    def test_book(self):
        res = self.book(provider_id=self.staff_member.pk, price="1.00", currency="UAH")
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(
            (res.data["status"], res.data["provider_name"], res.data["vendor"]["name"], res.data["starts_at"],
             res.data["ends_at"]),
            ("confirmed", "Staff Doe", "Salon", "2027-01-04T08:00:00Z", "2027-01-04T09:00:00Z"))
        self.assertNotIn(self.staff.email, str(res.data))
        self.assertEqual([b["id"] for b in self.mine()], [res.data["id"]])

    def test_booked_time_is_not_free(self):
        self.booked("10:00")
        self.assertEqual(self.times(), ["09:00", "11:00"])
        for clock in ("10:00", "10:15", "09:15", "10:45"):
            self.assertRefused(self.book(clock), "not_free")
        self.booked("09:00")
        self.booked("11:00")
        self.assertEqual(self.times(), [])

    def test_only_offered_times(self):
        for clock, day in [("08:00", MONDAY), ("11:15", MONDAY), ("09:07", MONDAY), ("10:00", "2027-01-05"),
                           ("10:00", "2026-12-28"), ("10:00", "2027-06-07"), ("10:00", "0001-01-01"),
                           ("10:00", "9999-12-31")]:
            with self.subTest(clock=clock, day=day):
                self.assertRefused(self.book(clock, day=day), "not_free")
        self.off("2027-01-04T10:00", "2027-01-04T11:00")
        self.assertRefused(self.book(), "not_free")
        self.assertFalse(Booking.objects.exists())

    def test_one_calendar_in_all_businesses(self):
        other = Vendor.objects.create(name="Other", timezone="Europe/Kyiv", currency="USD")
        member = VendorMember.objects.create(vendor=other, user=self.staff)
        self.work(0, "09:00", "12:00", member)
        service = Service.objects.create(vendor=other, name="X", price=1, duration_minutes=60)
        service.providers.add(member)
        self.booked(service=service)
        self.assertEqual(self.times(), ["09:00", "11:00"])
        self.assertRefused(self.book(), "not_free")

    def test_who_provides_it(self):
        self.service.providers.add(self.owner_member)
        self.work(0, "09:00", "12:00", self.owner_member)
        first = self.booked(provider_id=self.staff_member.pk)
        self.assertEqual(first.provider, self.staff)
        self.assertRefused(self.book(provider_id=self.staff_member.pk), "not_free")
        self.assertRefused(self.book(provider_id=self.admin_member.pk), "not_free")
        self.assertEqual(self.booked().provider, self.owner)  # the only one free
        self.assertRefused(self.book(), "not_free")
        Booking.objects.filter(provider=self.owner).delete()
        self.assertEqual(self.booked("09:00").provider, self.owner)  # has fewer bookings

    def test_keeps_what_was_agreed(self):
        booking = self.booked()
        Service.objects.filter(pk=self.service.pk).update(
            name="New", price=99, duration_minutes=10, is_hidden=True)
        shown = self.mine()[0]
        self.assertEqual((shown["service_name"], shown["price"], shown["ends_at"]),
                         ("Cut", "1.00", "2027-01-04T09:00:00Z"))
        self.assertEqual(booking.currency, "UAH")
        self.assertEqual(self.book("09:00").status_code, 404)  # hidden

    def test_changed_price(self):
        self.assertRefused(self.book(price="0.50", currency="UAH"), "price_changed")

    def test_changed_currency(self):
        """The same number is not the same price."""
        Vendor.objects.filter(pk=self.vendor.pk).update(currency="EUR")
        self.assertRefused(self.book(price="1.00", currency="UAH"), "price_changed")
        self.assertEqual(self.book(price="1.00").status_code, 400)
        self.assertEqual(self.book(currency="EUR").status_code, 400)
        self.assertFalse(Booking.objects.exists())
        booking = self.booked(price="1.00", currency="EUR")
        self.assertEqual((booking.price, booking.currency), (1, "EUR"))

    def test_access_and_input(self):
        self.client.force_authenticate(None)
        for method in ("get", "post"):
            self.assertEqual(getattr(self.client, method)(reverse("my-bookings")).status_code, 401)
        self.client.force_authenticate(self.customer)
        res = self.client.post(reverse("my-bookings"), {}, format="json")
        self.assertEqual((res.status_code, set(res.data)), (400, {"service_id", "starts_at"}))
        close_vendor(self.vendor)
        self.assertEqual(self.book().status_code, 404)

    def test_service_hidden_while_booking(self):
        Service.objects.filter(pk=self.service.pk).update(is_hidden=True)
        with self.assertRaises(VendorError) as caught:
            create_booking(self.customer, self.service, datetime(2027, 1, 4, 10, tzinfo=KYIV))
        self.assertEqual(caught.exception.code, "not_bookable")

    def test_database_prevents_double_bookings(self):
        booking = self.booked()
        booking.pk = None
        booking.customer = self.owner
        booking._state.adding = True
        booking.starts_at += timedelta(minutes=30)
        booking.ends_at += timedelta(minutes=30)
        booking.blocked_until = booking.ends_at
        with self.assertRaises(IntegrityError), transaction.atomic():
            booking.save()
        booking.starts_at += timedelta(minutes=30)
        booking.ends_at += timedelta(minutes=30)
        booking.blocked_until = booking.ends_at
        booking.save()  # begins when the first one ends


class BreakTests(BookingTestCase):
    """The staff member works 09:00-12:00."""

    def setUp(self):
        super().setUp()
        self.clean = self.make(60, self.staff_member, break_minutes=30)

    def test_break_after_a_booking(self):
        booking = self.booked("09:00", service=self.clean)
        self.assertEqual((booking.ends_at - booking.starts_at, booking.blocked_until - booking.ends_at),
                         (timedelta(minutes=60), timedelta(minutes=30)))
        self.assertEqual(self.times(), ["10:30", "10:45", "11:00"])  # also for other services
        self.assertRefused(self.book("10:00"), "not_free")
        self.booked("10:30")

    def test_break_before_the_next_booking(self):
        self.booked("10:30")  # a service without a break
        self.assertEqual(self.times(service=self.clean), ["09:00"])
        self.assertEqual(self.times(), ["09:00", "09:15", "09:30"])
        self.assertRefused(self.book("09:15", service=self.clean), "not_free")
        self.booked("09:00", service=self.clean)

    def test_break_may_be_after_work(self):
        self.assertEqual(self.times(service=self.clean)[-1], "11:00")
        self.assertFalse(self.listed(self.owner).data["results"])
        self.booked("11:00", service=self.clean)
        self.assertFalse(self.listed(self.owner).data["results"][0]["outside_work_time"])

    def test_break_over_midnight(self):
        self.work(0, "22:00", "00:00")
        self.work(1, "00:00", "02:00")
        self.booked("23:00", service=self.clean)
        self.assertEqual(self.times("2027-01-05")[0], "00:30")
        self.booked("01:00", day="2027-01-05")
        self.assertNotIn("23:45", self.times())

    def test_new_break_does_not_change_bookings(self):
        booking = self.booked("09:00", service=self.clean)
        self.edit(self.clean.pk, break_minutes=0)
        booking.refresh_from_db()
        self.assertEqual(booking.blocked_until - booking.ends_at, timedelta(minutes=30))

    def test_cancelling_frees_the_break(self):
        self.cancel(self.booked("09:00", service=self.clean))
        self.assertEqual(self.times()[0], "09:00")

    def test_database_keeps_the_break(self):
        booking = self.booked("09:00", service=self.clean)
        booking.pk = None
        booking._state.adding = True
        booking.starts_at = booking.ends_at
        booking.ends_at = booking.blocked_until = booking.starts_at + timedelta(minutes=15)
        with self.assertRaises(IntegrityError), transaction.atomic():
            booking.save()

    def test_customers_do_not_see_it(self):
        self.client.force_authenticate(None)
        page = self.client.get(reverse("public-vendor", args=[self.vendor.pk])).content.decode()
        self.assertNotIn("break", page)
        self.assertNotIn("blocked", str(self.book("09:00", service=self.clean).data))


class CancelTests(BookingTestCase):
    def test_customer(self):
        booking = self.booked()
        self.assertEqual(self.cancel(booking, self.owner).status_code, 404)
        res = self.cancel(booking)
        self.assertEqual((res.data["status"], res.data["cancelled_by"]), ("cancelled", "customer"))
        self.assertRefused(self.cancel(booking), "not_confirmed")
        self.assertEqual((len(self.mine()), len(self.mine(when="past"))), (0, 1))
        self.booked()  # the time is free again

    def test_not_after_it_began(self):
        booking = self.booked()
        self.set_now("2027-01-04T10:00")
        self.assertRefused(self.cancel(booking), "already_begun")

    def test_business(self):
        booking = self.booked()
        self.assertRefused(self.set_status(booking, "completed"), "not_begun")
        res = self.set_status(booking, "cancelled", self.admin)
        self.assertEqual((res.data["status"], res.data["cancelled_by"]), ("cancelled", "business"))
        event = self.call(self.owner, "get", "history", self.vendor.pk).data["results"][0]
        self.assertEqual((event["action"], event["actor_name"], event["target_name"]),
                         ("booking.cancelled", "Admin Doe", "Stranger Doe"))

    def test_completed_and_no_show(self):
        came, missed = self.booked("09:00"), self.booked("10:00")
        self.set_now("2027-01-04T13:00")
        self.assertEqual(self.set_status(came, "completed").data["status"], "completed")
        self.assertEqual(self.set_status(missed, "no_show", self.staff).data["status"], "no_show")
        self.assertRefused(self.set_status(came, "cancelled"), "not_confirmed")
        self.assertEqual(self.set_status(came, "confirmed").status_code, 400)
        self.assertEqual([b["status"] for b in self.mine(when="past")], ["no_show", "completed"])


class BusinessListTests(BookingTestCase):
    def test_who_sees_what(self):
        self.service.providers.add(self.owner_member)
        self.work(0, "09:00", "12:00", self.owner_member)
        staffs = self.booked("09:00", provider_id=self.staff_member.pk)
        owners = self.booked("10:00", provider_id=self.owner_member.pk)
        ids = lambda user: [b["id"] for b in self.listed(user).data["results"]]
        self.assertEqual(ids(self.owner), [str(staffs.pk), str(owners.pk)])
        self.assertEqual(ids(self.admin), ids(self.owner))
        self.assertEqual(ids(self.staff), [str(staffs.pk)])
        self.assertEqual(self.listed(self.customer).status_code, 404)
        self.assertEqual(self.set_status(owners, "cancelled", self.staff).status_code, 404)
        self.assertEqual(self.set_status(owners, "cancelled", self.customer).status_code, 404)
        other = Vendor.objects.create(name="Other", timezone="UTC", currency="USD")
        VendorMember.objects.create(vendor=other, user=self.customer, role="owner")
        self.assertEqual(self.set_status(owners, "cancelled", self.customer, other).status_code, 404)

    def test_customer_contacts(self):
        self.booked()
        shown = self.listed(self.owner)
        self.assertEqual(shown.data["results"][0]["customer_phone"], "+380507770001")
        self.assertNotIn(self.customer.email, shown.content.decode())
        self.set_now("2027-01-04T12:00")
        self.assertIsNone(self.listed(self.owner, "past").data["results"][0]["customer_phone"])

    def test_affected_by_time_off_or_new_hours(self):
        booking = self.booked()
        flag = lambda: self.listed(self.owner).data["results"][0]["outside_work_time"]
        self.assertFalse(flag())
        self.off("2027-01-04T10:30", "2027-01-04T10:45")
        self.assertTrue(flag())
        TimeOff.objects.all().delete()
        self.staff_member.working_hours.all().delete()
        self.assertTrue(flag())
        booking.refresh_from_db()
        self.assertEqual(booking.status, "confirmed")

    def test_person_taken_off_the_service(self):
        booking = self.booked()
        flag = lambda when="upcoming": self.listed(self.owner, when).data["results"][0]["no_longer_provides"]
        self.assertFalse(flag())
        self.edit(self.service.pk, provider_ids=[self.owner_member.pk])
        self.assertTrue(flag())
        booking.refresh_from_db()
        self.assertEqual((booking.status, booking.provider), ("confirmed", self.staff))
        self.edit(self.service.pk, is_hidden=True, provider_ids=[self.staff_member.pk])
        self.assertFalse(flag())  # hiding the service alone is no reason to act
        self.edit(self.service.pk, provider_ids=[])
        self.set_status(booking, "cancelled")
        self.assertFalse(flag("past"))

    def test_does_not_query_per_booking(self):
        def queries():
            self.client.force_authenticate(self.owner)
            # membership, count, bookings, members, hours, time off, who provides what
            with self.assertNumQueries(7):
                self.client.get(reverse("vendor-bookings", args=[self.vendor.pk]))
        for clock in ("09:00", "10:00", "11:00"):
            self.booked(clock)
            queries()


class LeavingTests(BookingTestCase):
    def test_member_with_bookings_cannot_leave_or_be_suspended(self):
        booking = self.booked()
        self.assertRefused(self.member_call(self.owner, "post", "member-suspend", self.staff_member), "has_bookings")
        for user in (self.owner, self.staff):
            self.assertRefused(self.member_call(user, "delete", "member", self.staff_member), "has_bookings")
        self.set_status(booking, "cancelled", self.staff)
        self.assertEqual(self.member_call(self.staff, "delete", "member", self.staff_member).status_code, 204)
        self.assertEqual(self.listed(self.owner, "past").data["results"][0]["provider_name"], "Staff Doe")

    def test_closing_cancels_future_bookings(self):
        self.booked()
        vendor = Vendor.objects.get(pk=self.vendor.pk)
        vendor.is_active = False
        update_vendor(vendor, {})  # as in the admin site
        past = self.mine(when="past")[0]
        self.assertEqual((past["status"], past["cancelled_by"], past["vendor"]["is_active"]),
                         ("cancelled", "business", False))

    def test_deleting_accounts(self):
        done = self.booked("09:00")
        self.set_now("2027-01-04T09:00")
        self.set_status(done, "completed")
        future = self.booked("11:00")
        delete_account(self.customer)
        future.refresh_from_db()
        done.refresh_from_db()
        self.assertEqual((future.status, future.cancelled_by, done.status), ("cancelled", "customer", "completed"))
        shown = self.listed(self.owner, "past")
        self.assertEqual({(b["customer_name"], b["customer_phone"]) for b in shown.data["results"]},
                         {("Deleted user", None)})

        other = make_user("other")
        booking = self.booked("11:00", user=other)
        delete_account(self.staff)
        booking.refresh_from_db()
        self.assertEqual((booking.status, booking.cancelled_by), ("cancelled", "business"))

    def test_owner_deletes_account(self):
        booking = self.booked()
        delete_account(self.owner)
        booking.refresh_from_db()
        self.assertEqual(booking.cancelled_by, "business")

    def test_exports_and_erased_business(self):
        self.booked()
        res = self.call(self.owner, "post", "export", self.vendor.pk)
        self.assertEqual([(b["customer"], b["provider"]) for b in res.data["bookings"]],
                         [("Stranger Doe", "Staff Doe")])
        self.assertNotIn(self.customer.email, res.content.decode())
        self.assertEqual(export_account(self.customer)["bookings"][0]["business"], "Salon")
        provided = export_account(self.staff)["bookings_as_provider"]
        self.assertEqual(len(provided), 1)
        self.assertNotIn("Stranger", str(provided))

        close_vendor(self.vendor)
        Vendor.objects.update(closed_at=timezone.now() - timedelta(days=366))
        apply_retention_rules()
        self.assertEqual(self.mine(when="past")[0]["vendor"]["name"], "Closed business")


class SimultaneousTests(TransactionTestCase):
    """With real parallel transactions, so nothing here runs inside one."""

    def setUp(self):
        self.vendor = Vendor.objects.create(name="Salon", timezone="Europe/Kyiv", currency="UAH")
        self.staff = make_user("staff")
        self.customers = [make_user(f"customer{n}") for n in range(4)]
        self.day = timezone.now().astimezone(KYIV).date() + timedelta(days=7)
        self.service = self.make_service(self.vendor)

    def make_service(self, vendor):
        member, _ = VendorMember.objects.get_or_create(vendor=vendor, user=self.staff)
        member.working_hours.create(weekday=self.day.weekday(), start_time="09:00", end_time="12:00")
        service = Service.objects.create(vendor=vendor, name="Cut", price=1, duration_minutes=60)
        service.providers.add(member)
        return service

    def race(self, *bookings):
        """Runs create_booking() for all (customer, service, hour) at the same moment."""
        barrier, results = Barrier(len(bookings)), []

        def run(customer, service, clock):
            starts_at = datetime.combine(self.day, datetime.min.time(), KYIV) + clock
            try:
                barrier.wait(timeout=10)
                create_booking(customer, service, starts_at.astimezone(dt_timezone.utc))
                results.append("booked")
            except VendorError as exc:
                results.append(exc.code)
            except Exception as exc:
                results.append(repr(exc))
            finally:
                connection.close()

        threads = [Thread(target=run, args=booking) for booking in bookings]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)
        return sorted(results)

    def test_same_time(self):
        results = self.race(*[(c, self.service, timedelta(hours=10)) for c in self.customers])
        self.assertEqual(results, ["booked", "not_free", "not_free", "not_free"])
        self.assertEqual(Booking.objects.count(), 1)

    def test_overlapping_times(self):
        results = self.race(*[
            (c, self.service, timedelta(hours=9, minutes=45 + 15 * n)) for n, c in enumerate(self.customers)])
        self.assertEqual(results.count("booked"), 1, results)
        self.assertEqual(results.count("not_free"), 3, results)

    def test_same_person_in_two_businesses(self):
        other = self.make_service(Vendor.objects.create(name="Other", timezone="Europe/Kyiv", currency="USD"))
        results = self.race(*[
            (c, service, timedelta(hours=10))
            for c, service in zip(self.customers, [self.service, other] * 2)])
        self.assertEqual(results, ["booked", "not_free", "not_free", "not_free"])

    def test_different_times(self):
        results = self.race(*[(c, self.service, timedelta(hours=9 + n)) for n, c in enumerate(self.customers[:3])])
        self.assertEqual(results, ["booked"] * 3)


class EnteredBookingTests(BookingTestCase):
    """Bookings the business enters itself, for customers who call."""

    def enter(self, user=None, clock="10:00", **data):
        self.client.force_authenticate(user or self.owner)
        starts_at = datetime.fromisoformat(f"{MONDAY}T{clock}").replace(tzinfo=KYIV)
        return self.client.post(reverse("vendor-bookings", args=[self.vendor.pk]), {
            "service_id": self.service.pk, "starts_at": starts_at.isoformat(),
            "customer_name": " Olha\n Call ", "customer_phone": "+38 (050) 999-00-01", **data,
        }, format="json")

    def entered(self, *args, **kwargs) -> Booking:
        res = self.enter(*args, **kwargs)
        self.assertEqual(res.status_code, 201, res.data)
        return Booking.objects.get(pk=res.data["id"])

    def test_enter(self):
        res = self.enter(provider_id=self.staff_member.pk)
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(
            [res.data[key] for key in ("customer_name", "customer_phone", "has_account", "provider_name", "status")],
            ["Olha Call", "+380509990001", False, "Staff Doe", "confirmed"])
        self.assertEqual(self.times(), ["09:00", "11:00"])
        self.assertRefused(self.book(), "not_free")
        self.assertRefused(self.enter(), "not_free")
        self.assertRefused(self.enter(clock="08:00"), "not_free")
        self.assertEqual(self.entered(clock="11:00", customer_phone="").customer_phone, "")
        self.assertEqual(len(self.listed(self.staff).data["results"]), 2)

    def test_price_told_on_the_phone(self):
        self.assertRefused(self.enter(price="1.00", currency="EUR"), "price_changed")
        self.entered(price="1.00", currency="UAH")

    def test_who_can_enter(self):
        self.service.providers.add(self.owner_member)
        self.work(0, "09:00", "12:00", self.owner_member)
        self.assertEqual(self.enter(self.customer).status_code, 404)
        self.assertEqual(self.enter(self.staff, provider_id=self.owner_member.pk).status_code, 403)
        self.assertEqual(self.entered(self.staff).provider, self.staff)
        self.assertRefused(self.enter(self.staff), "not_free")  # not silently with someone else
        self.assertEqual(self.entered(self.admin).provider, self.owner)
        self.staff_member.suspended_at = timezone.now()
        self.staff_member.save()
        self.assertEqual(self.enter(self.staff, "11:00").status_code, 403)

    def test_input(self):
        for field, value in [("customer_name", ""), ("customer_name", "evil.com"), ("customer_phone", "123")]:
            res = self.enter(**{field: value})
            self.assertEqual((res.status_code, list(res.data)), (400, [field]))
        Service.objects.filter(pk=self.service.pk).update(is_hidden=True)
        self.assertEqual(self.enter().status_code, 404)

    def test_finish_and_erase_the_phone_number(self):
        booking = self.entered()
        apply_retention_rules()
        booking.refresh_from_db()
        self.assertEqual(booking.guest_phone, "+380509990001")
        self.set_now("2027-01-04T13:00")
        self.assertEqual(self.set_status(booking, "no_show").data["customer_phone"], None)
        apply_retention_rules(dry_run=True)
        booking.refresh_from_db()
        self.assertEqual(booking.guest_phone, "+380509990001")
        self.assertEqual(apply_retention_rules()["phone numbers in past bookings"], 1)
        booking.refresh_from_db()
        self.assertEqual((booking.guest_phone, booking.guest_name), ("", "Olha Call"))

    def test_cancel_export_close_and_erase(self):
        self.set_status(self.entered(), "cancelled")
        event = self.call(self.owner, "get", "history", self.vendor.pk).data["results"][0]
        self.assertEqual((event["target_name"], event["details"]["guest"]), (None, True))
        self.assertNotIn("Olha", str(event))
        booking = self.entered()
        exported = self.call(self.owner, "post", "export", self.vendor.pk).data["bookings"]
        self.assertEqual({b["customer"] for b in exported}, {"Olha Call"})
        self.assertRefused(self.member_call(self.owner, "post", "member-suspend", self.staff_member), "has_bookings")
        close_vendor(self.vendor)
        booking.refresh_from_db()
        self.assertEqual(booking.status, "cancelled")
        Vendor.objects.update(closed_at=timezone.now() - timedelta(days=366))
        apply_retention_rules()
        self.assertEqual(set(Booking.objects.values_list("guest_name", "guest_phone")), {("Deleted user", "")})

    def test_database_needs_exactly_one_customer(self):
        for values in ({"guest_name": ""}, {"customer": self.customer}):
            with self.assertRaises(IntegrityError), transaction.atomic():
                booking = self.entered()
                Booking.objects.filter(pk=booking.pk).update(**values)


class DeletedCustomerTests(BookingTestCase):
    def test_account_deleted_while_booking(self):
        """The request was already allowed, then waited for the deletion to finish."""
        delete_account(self.customer)
        with self.assertRaises(VendorError) as caught:
            create_booking(self.customer, self.service, datetime(2027, 1, 4, 10, tzinfo=KYIV))
        self.assertEqual(caught.exception.code, "account_deleted")
        self.assertFalse(Booking.objects.exists())


class MoveTests(BookingTestCase):
    def url(self, booking, user=None, name="time"):
        if user is None:
            return reverse(f"my-booking-{name}", args=[booking.pk])
        return reverse(f"vendor-booking-{name}", args=[self.vendor.pk, booking.pk])

    def move(self, booking, clock="11:00", user=None, day=MONDAY, **data):
        """By the customer, or by `user` of the business."""
        self.client.force_authenticate(user or self.customer)
        starts_at = datetime.fromisoformat(f"{day}T{clock}").replace(tzinfo=KYIV)
        return self.client.put(
            self.url(booking, user), {"starts_at": starts_at.isoformat(), **data}, format="json")

    def offered(self, booking, user=None):
        self.client.force_authenticate(user or self.customer)
        res = self.client.get(self.url(booking, user), {"date": MONDAY})
        self.assertEqual(res.status_code, 200, res.data)
        return [datetime.fromisoformat(t["starts_at"]).astimezone(KYIV).strftime("%H:%M") for t in res.data]

    def test_move(self):
        booking = self.booked("10:00")
        res = self.move(booking, "10:15")  # overlaps its own old time
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual((res.data["starts_at"], res.data["ends_at"], res.data["provider_name"]),
                         ("2027-01-04T08:15:00Z", "2027-01-04T09:15:00Z", "Staff Doe"))
        self.assertEqual(self.move(booking, "11:00").status_code, 200)
        self.assertEqual(self.times(), ["09:00", "09:15", "09:30", "09:45", "10:00"])
        self.assertEqual(Booking.objects.count(), 1)

    def test_offered_times(self):
        booking = self.booked("10:00")
        self.assertEqual(self.offered(booking), ["09:00", "09:15", "09:30", "09:45", "10:15", "10:30", "10:45", "11:00"])
        self.assertEqual(self.offered(booking, self.owner), self.offered(booking))
        other = self.booked("11:00")
        self.assertEqual(self.offered(booking), ["09:00", "09:15", "09:30", "09:45"])
        self.assertRefused(self.move(booking, "11:00"), "not_free")
        self.assertRefused(self.move(booking, "10:00"), "not_free")  # where it is already
        self.assertRefused(self.move(booking, "08:00"), "not_free")
        booking.refresh_from_db()
        self.assertEqual(booking.starts_at, datetime(2027, 1, 4, 10, tzinfo=KYIV))
        self.assertEqual(self.offered(other, self.staff), ["09:00"])

    def test_next_free_day(self):
        booking = self.booked("10:00")
        for user in (None, self.staff):
            self.client.force_authenticate(user or self.customer)
            url = self.url(booking, user, "next-free-day")
            self.assertEqual(self.client.get(url, {"after": "2027-01-01"}).data, {"date": MONDAY})
            self.assertEqual(self.client.get(url, {"after": MONDAY}).data, {"date": "2027-01-11"})

    def test_keeps_price_duration_and_break(self):
        Service.objects.filter(pk=self.service.pk).update(break_minutes=10)
        booking = self.booked("09:00")
        Service.objects.filter(pk=self.service.pk).update(price=99, duration_minutes=170, break_minutes=0, name="New")
        self.assertEqual(self.move(booking, "11:00").status_code, 200)
        booking.refresh_from_db()
        self.assertEqual((booking.price, booking.service_name, booking.ends_at, booking.blocked_until), (
            1, "Cut", datetime(2027, 1, 4, 12, tzinfo=KYIV), datetime(2027, 1, 4, 12, 10, tzinfo=KYIV)))
        self.service.refresh_from_db()
        self.assertEqual(self.service.duration_minutes, 170)

    def test_person(self):
        self.service.providers.add(self.owner_member)
        self.work(0, "09:00", "13:00", self.owner_member)
        booking = self.booked("10:00", provider_id=self.staff_member.pk)
        self.booked("09:00", provider_id=self.staff_member.pk)  # so the owner has fewer
        self.assertEqual(self.move(booking, "11:00").data["provider_name"], "Staff Doe")
        self.assertEqual(self.move(booking, "12:00").data["provider_name"], "Owner Doe")  # the only one free
        self.assertEqual(
            self.move(booking, "10:00", provider_id=self.staff_member.pk).data["provider_name"], "Staff Doe")
        self.assertRefused(self.move(booking, "12:00", provider_id=self.staff_member.pk), "not_free")
        res = self.move(booking, "10:00", provider_id=self.owner_member.pk)  # only the person
        self.assertEqual(res.data["provider_name"], "Owner Doe")

    def test_access(self):
        self.service.providers.add(self.owner_member)
        self.work(0, "09:00", "12:00", self.owner_member)
        booking = self.booked("10:00", provider_id=self.staff_member.pk)
        owners = self.booked("10:00", provider_id=self.owner_member.pk)
        self.assertEqual(self.move(booking, "11:00", self.staff).status_code, 200)
        self.assertEqual(self.move(booking, "09:00", self.staff, provider_id=self.owner_member.pk).status_code, 403)
        self.assertEqual(self.move(owners, "11:00", self.staff).status_code, 404)
        self.assertEqual(self.move(owners, "11:00", self.admin).status_code, 200)
        self.assertEqual(self.move(owners, "11:00", self.customer).status_code, 404)  # not of the business
        for user in (self.owner, None):  # not their booking; not logged in
            self.client.force_authenticate(user)
            for name in ("time", "next-free-day"):
                self.assertEqual(self.client.get(self.url(booking, name=name)).status_code, 404 if user else 401)
            self.assertEqual(
                self.client.put(self.url(booking), {"starts_at": "2027-01-04T09:00Z"}).status_code, 404 if user else 401)
        self.client.force_authenticate(self.customer)
        self.assertEqual(self.client.put(self.url(booking), {}).status_code, 400)
        self.assertEqual(self.client.get(self.url(booking)).status_code, 400)

    def test_staff_keep_it(self):
        self.service.providers.add(self.owner_member)
        self.work(0, "09:00", "13:00", self.owner_member)
        booking = self.booked("10:00", provider_id=self.staff_member.pk)
        self.assertRefused(self.move(booking, "12:00", self.staff), "not_free")  # only the owner is free

    def assertCannotMove(self, booking, code):
        for user in (None, self.owner):
            self.assertRefused(self.move(booking, "11:00", user), code)
            self.assertRefused(self.client.get(self.url(booking, user), {"date": MONDAY}), code)

    def test_when_it_cannot_be_moved(self):
        booking = self.booked("10:00")
        Service.objects.filter(pk=self.service.pk).update(is_hidden=True)
        self.assertCannotMove(booking, "not_bookable")
        Booking.objects.filter(pk=booking.pk).update(service=None)
        self.assertCannotMove(booking, "not_bookable")
        Booking.objects.filter(pk=booking.pk).update(service=self.service)
        Service.objects.filter(pk=self.service.pk).update(is_hidden=False)
        self.set_now("2027-01-04T10:00")
        self.assertCannotMove(booking, "already_begun")
        for status in ("completed", "no_show", "cancelled"):
            Booking.objects.filter(pk=booking.pk).update(status=status)
            self.assertCannotMove(booking, "not_confirmed")

    def test_history(self):
        booking = self.booked("10:00")
        self.move(booking, "09:00")  # customers are not in the history
        self.move(booking, "11:00", self.admin)
        events = self.call(self.owner, "get", "history", self.vendor.pk).data["results"]
        self.assertEqual([e["action"] for e in events if e["action"].startswith("booking")], ["booking.moved"])
        self.assertEqual((events[0]["actor_name"], events[0]["target_name"], events[0]["details"]), (
            "Admin Doe", "Stranger Doe", {
                "name": "Cut", "starts_at": "2027-01-04T09:00:00+00:00", "old_starts_at": "2027-01-04T07:00:00+00:00"}))
