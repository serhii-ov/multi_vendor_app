from datetime import time
from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from users.models import CustomUser
from users.services import delete_account
from vendors.models import StaffInvitation, Vendor, VendorMember
from vendors.services import VendorError, close_vendor, set_working_hours


def make_user(name, **extra):
    extra = {"is_email_verified": True, "is_phone_verified": True, **extra}
    return CustomUser.objects.create_user(
        f"{name}@example.com", None, first_name=name.title(), last_name="Doe", **extra
    )


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class VendorTestCase(APITestCase):
    def setUp(self):
        cache.clear()  # throttling
        self.owner, self.staff, self.stranger = map(make_user, ["owner", "staff", "stranger"])
        self.vendor = Vendor.objects.create(name="Salon", timezone="Europe/Kyiv", currency="UAH")
        self.owner_member = self.join(self.owner, "owner")
        self.staff_member = self.join(self.staff)

    def join(self, user, role="staff"):
        return VendorMember.objects.create(vendor=self.vendor, user=user, role=role)

    def call(self, user, method, name, *args, data=None):
        self.client.force_authenticate(user)
        return getattr(self.client, method)(reverse(f"vendors:{name}", args=args), data, format="json")


class BusinessTests(VendorTestCase):
    def test_user_creates_business_and_becomes_owner(self):
        res = self.call(self.stranger, "post", "list", data={
            "name": " My\n Shop ", "phone_number": "+38 (050) 123-45-67", "timezone": "Europe/Kyiv",
            "currency": "UAH",
        })
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data["role"], "owner")
        self.assertEqual(res.data["vendor"]["name"], "My Shop")
        self.assertEqual(res.data["vendor"]["phone_number"], "+380501234567")
        mine = self.call(self.stranger, "get", "list").data
        self.assertEqual([m["vendor"]["name"] for m in mine], ["My Shop"])

    def test_invalid_input(self):
        res = self.call(self.stranger, "post", "list", data={
            "name": "", "phone_number": "123", "timezone": "Mars/Base", "currency": "1",
        })
        self.assertEqual(res.status_code, 400)
        self.assertEqual(set(res.data), {"name", "phone_number", "timezone", "currency"})

    def test_links_in_the_name_are_rejected(self):
        res = self.call(self.stranger, "post", "list", data={
            "name": "Salon evil.com", "timezone": "UTC", "currency": "USD",
        })
        self.assertEqual((res.status_code, list(res.data)), (400, ["name"]))
        res = self.call(self.owner, "patch", "detail", self.vendor.pk, data={"name": "www.evil"})
        self.assertEqual((res.status_code, list(res.data)), (400, ["name"]))

    def test_address(self):
        res = self.call(self.owner, "patch", "detail", self.vendor.pk, data={"address": " Main St. 1,\n Kyiv "})
        self.assertEqual(res.data["vendor"]["address"], "Main St. 1, Kyiv")
        res = self.call(self.owner, "patch", "detail", self.vendor.pk, data={"address": "x" * 301})
        self.assertEqual((res.status_code, list(res.data)), (400, ["address"]))
        self.vendor.refresh_from_db()
        close_vendor(self.vendor)
        self.vendor.refresh_from_db()
        self.assertEqual(self.vendor.address, "")

    def test_timezone_and_currency_are_required(self):
        res = self.call(self.stranger, "post", "list", data={"name": "My Shop"})
        self.assertEqual(res.status_code, 400)
        self.assertEqual(set(res.data), {"timezone", "currency"})

    def test_unverified_user_cannot_create(self):
        res = self.call(make_user("new", is_phone_verified=False), "post", "list", data={
            "name": "X", "timezone": "UTC", "currency": "USD",
        })
        self.assertEqual((res.status_code, res.data["code"]), (403, "not_verified"))

    def test_login_required(self):
        self.assertEqual(self.call(None, "get", "list").status_code, 401)

    def test_only_owner_edits_and_strangers_see_nothing(self):
        for user, read, write in [(self.owner, 200, 200), (self.staff, 200, 403), (self.stranger, 404, 404)]:
            with self.subTest(user=user.email):
                self.assertEqual(self.call(user, "get", "detail", self.vendor.pk).status_code, read)
                res = self.call(user, "patch", "detail", self.vendor.pk, data={"name": "New"})
                self.assertEqual(res.status_code, write)

    def test_closed_business_is_hidden(self):
        Vendor.objects.update(is_active=False)
        self.assertEqual(self.call(self.owner, "get", "detail", self.vendor.pk).status_code, 404)
        self.assertEqual(self.call(self.owner, "get", "list").data, [])


class StaffTests(VendorTestCase):
    def invite(self, email="Stranger@Example.com", user=None):
        with self.captureOnCommitCallbacks(execute=True):
            return self.call(user or self.owner, "post", "invitations", self.vendor.pk,
                             data={"email": email, "job_title": "Barber"})

    @override_settings(FRONTEND_URL="https://site.test")
    def test_invite_and_accept(self):
        self.assertEqual(self.invite().status_code, 201)
        self.assertEqual(mail.outbox[0].to, ["stranger@example.com"])
        self.assertIn("Position: Barber", mail.outbox[0].body)
        for path in ("businesses", "register"):
            self.assertIn(f"https://site.test/{path}\n", mail.outbox[0].body)

        invitation = self.call(self.stranger, "get", "my-invitations").data[0]
        self.assertEqual(invitation["vendor_name"], "Salon")
        res = self.call(self.stranger, "post", "invitation-accept", invitation["id"])
        self.assertEqual((res.status_code, res.data["role"], res.data["job_title"]), (200, "staff", "Barber"))
        self.assertFalse(StaffInvitation.objects.exists())
        self.assertEqual(len(self.call(self.stranger, "get", "members", self.vendor.pk).data), 3)

    def test_decline_and_cancel(self):
        pk = self.invite().data["id"]
        self.assertEqual(self.call(self.stranger, "post", "invitation-decline", pk).status_code, 204)
        pk = self.invite().data["id"]
        self.assertEqual(self.call(self.owner, "delete", "invitation", self.vendor.pk, pk).status_code, 204)
        self.assertEqual(self.call(self.stranger, "post", "invitation-accept", pk).status_code, 404)

    def test_invitation_is_personal(self):
        pk = self.invite().data["id"]
        self.assertEqual(self.call(self.staff, "post", "invitation-accept", pk).status_code, 404)
        CustomUser.objects.filter(pk=self.stranger.pk).update(is_email_verified=False)
        self.stranger.refresh_from_db()
        self.assertEqual(self.call(self.stranger, "post", "invitation-accept", pk).status_code, 404)

    def test_duplicates_rejected(self):
        self.invite()
        self.assertEqual(self.invite().data["code"], "already_invited")
        self.assertEqual(self.invite("staff@example.com").data["code"], "already_member")
        self.assertEqual(len(mail.outbox), 1)

    def test_staff_cannot_manage_the_team(self):
        other = self.join(self.stranger)
        self.assertEqual(self.invite(user=self.staff).status_code, 403)
        self.assertEqual(self.call(self.staff, "get", "invitations", self.vendor.pk).status_code, 403)
        self.assertEqual(self.call(self.staff, "delete", "member", self.vendor.pk, other.pk).status_code, 403)
        res = self.call(self.staff, "patch", "member", self.vendor.pk, self.staff_member.pk, data={"job_title": "Boss"})
        self.assertEqual(res.status_code, 403)

    def test_role_cannot_be_changed_through_the_api(self):
        res = self.call(self.owner, "patch", "member", self.vendor.pk, self.staff_member.pk,
                        data={"job_title": "Senior", "role": "owner"})
        self.assertEqual((res.data["job_title"], res.data["role"]), ("Senior", "staff"))

    def test_remove_and_leave(self):
        other = self.join(self.stranger)
        self.assertEqual(self.call(self.owner, "delete", "member", self.vendor.pk, other.pk).status_code, 204)
        self.assertEqual(self.call(self.staff, "delete", "member", self.vendor.pk, self.staff_member.pk).status_code, 204)
        res = self.call(self.owner, "delete", "member", self.vendor.pk, self.owner_member.pk)
        self.assertEqual(res.data["code"], "owner_cannot_leave")

    def test_invitations_are_throttled(self):
        for n in range(30):
            self.invite(f"p{n}@example.com")
        self.assertEqual(self.invite().status_code, 429)
        self.assertEqual(self.call(self.owner, "get", "invitations", self.vendor.pk).status_code, 200)


class WorkTimeTests(VendorTestCase):
    WEEK = [
        {"weekday": 0, "start_time": "14:00:00", "end_time": "00:00:00"},
        {"weekday": 0, "start_time": "09:00:00", "end_time": "13:00:00"},
        {"weekday": 1, "start_time": "09:00:00", "end_time": "18:00:00"},
    ]

    def hours(self, user, member=None, intervals=None):
        method, data = ("get", None) if intervals is None else ("put", {"intervals": intervals})
        return self.call(user, method, "working-hours", self.vendor.pk, (member or self.staff_member).pk, data=data)

    def test_staff_sets_and_replaces_own_week(self):
        res = self.hours(self.staff, intervals=self.WEEK)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data["timezone"], "Europe/Kyiv")
        self.assertEqual([i["start_time"] for i in res.data["intervals"]], ["09:00:00", "14:00:00", "09:00:00"])
        self.assertEqual(len(self.hours(self.staff, intervals=self.WEEK[2:]).data["intervals"]), 1)
        self.assertEqual(self.hours(self.staff, intervals=[]).data["intervals"], [])

    def test_bad_intervals_rejected_and_old_week_kept(self):
        self.hours(self.staff, intervals=self.WEEK)
        day = {"weekday": 0}
        for bad in (
            [{**day, "start_time": "10:00", "end_time": "09:00"}],
            [{**day, "start_time": "10:00", "end_time": "10:00"}],
            [{"weekday": 7, "start_time": "09:00", "end_time": "10:00"}],
            [{**day, "start_time": "09:00", "end_time": "12:00"}, {**day, "start_time": "11:00", "end_time": "13:00"}],
            [{**day, "start_time": "09:00", "end_time": "00:00"}, {**day, "start_time": "20:00", "end_time": "21:00"}],
        ):
            with self.subTest(bad=bad):
                self.assertEqual(self.hours(self.staff, intervals=bad).status_code, 400)
        self.assertEqual(len(self.hours(self.staff).data["intervals"]), 3)

    def test_service_rejects_overlap_without_the_serializer(self):
        self.hours(self.staff, intervals=self.WEEK)
        with self.assertRaises(VendorError) as caught:
            set_working_hours(self.staff_member, [
                {"weekday": 0, "start_time": time(9), "end_time": time(12)},
                {"weekday": 0, "start_time": time(11), "end_time": time(13)},
            ])
        self.assertEqual(caught.exception.code, "working_hours_overlap")
        self.assertEqual(self.staff_member.working_hours.count(), 3)

    def test_touching_intervals_allowed(self):
        week = [
            {"weekday": 0, "start_time": "13:00", "end_time": "00:00"},
            {"weekday": 0, "start_time": "09:00", "end_time": "13:00"},
            {"weekday": 1, "start_time": "00:00", "end_time": "09:00"},
        ]
        self.assertEqual(self.hours(self.staff, intervals=week).status_code, 200)

    def admin_save(self, *rows):
        """Submit the member's admin page. Each row: (saved WorkingHours or None, start, end, delete)."""
        admin_user = CustomUser.objects.filter(is_superuser=True).first() or make_user(
            "admin", is_staff=True, is_superuser=True
        )
        self.client.force_login(admin_user)
        member = self.staff_member
        data = {
            "user": member.user_id, "vendor": member.vendor_id, "role": member.role, "job_title": "",
            "time_off-TOTAL_FORMS": 0, "time_off-INITIAL_FORMS": 0,
            "working_hours-TOTAL_FORMS": len(rows),
            "working_hours-INITIAL_FORMS": sum(row[0] is not None for row in rows),
        }
        for n, (saved, start, end, delete) in enumerate(rows):
            prefix = f"working_hours-{n}-"
            data |= {
                prefix + "id": saved.pk if saved else "", prefix + "member": member.pk,
                prefix + "weekday": 0, prefix + "start_time": start, prefix + "end_time": end,
            }
            if delete:
                data[prefix + "DELETE"] = "on"
        return self.client.post(reverse("admin:vendors_vendormember_change", args=[member.pk]), data)

    def test_admin_rejects_overlap(self):
        res = self.admin_save((None, "09:00", "13:00", False), (None, "12:00", "18:00", False))
        self.assertContains(res, "Intervals on the same day must not overlap.")
        self.assertFalse(self.staff_member.working_hours.exists())

        res = self.admin_save((None, "09:00", "13:00", False), (None, "13:00", "18:00", False))
        self.assertEqual(res.status_code, 302)
        self.assertEqual(self.staff_member.working_hours.count(), 2)

    def test_admin_checks_the_submitted_week_not_the_saved_one(self):
        self.admin_save((None, "09:00", "13:00", False), (None, "13:00", "18:00", False))
        first, second = self.staff_member.working_hours.all()
        res = self.admin_save((first, "09:00", "14:00", False), (second, "14:00", "18:00", False))
        self.assertEqual(res.status_code, 302)
        res = self.admin_save((first, "09:00", "18:00", False), (second, "14:00", "18:00", True))
        self.assertEqual(res.status_code, 302)
        self.assertEqual(self.staff_member.working_hours.count(), 1)

    def test_owner_sees_but_cannot_change_others_do_neither(self):
        other = self.join(self.stranger)
        self.assertEqual(self.hours(self.owner).status_code, 200)
        self.assertEqual(self.hours(self.owner, intervals=[]).status_code, 403)
        self.assertEqual(self.hours(self.staff, member=other).status_code, 403)
        self.assertEqual(self.hours(self.owner, member=self.owner_member, intervals=self.WEEK).status_code, 200)

    def second_job(self, timezone, start, end, weekday=0):
        """The staff user also works at another business."""
        vendor = Vendor.objects.create(name="Second", timezone=timezone, currency="USD")
        member = VendorMember.objects.create(vendor=vendor, user=self.staff)
        member.working_hours.create(weekday=weekday, start_time=start, end_time=end)
        return vendor

    def set_day(self, start, end, weekday=0):
        return self.hours(self.staff, intervals=[{"weekday": weekday, "start_time": start, "end_time": end}])

    def test_overlap_with_another_business_rejected(self):
        vendor = self.second_job("Europe/Kyiv", "09:00", "13:00")
        res = self.set_day("12:00", "18:00")
        self.assertEqual((res.status_code, res.data["code"]), (409, "working_hours_conflict"))
        self.assertIn("Second", res.data["detail"])
        self.assertFalse(self.staff_member.working_hours.exists())
        self.assertEqual(self.set_day("13:00", "18:00").status_code, 200)
        self.assertEqual(self.set_day("12:00", "18:00", weekday=1).status_code, 200)
        self.assertEqual(self.hours(self.owner, member=self.owner_member, intervals=self.WEEK).status_code, 200)

        Vendor.objects.filter(pk=vendor.pk).update(is_active=False)
        self.assertEqual(self.set_day("12:00", "18:00").status_code, 200)

    def test_other_business_compared_in_its_own_time_zone(self):
        # Kyiv is 2 hours ahead of UTC in winter and 3 in summer: this is 11:00-14:00 there.
        self.second_job("UTC", "09:00", "11:00")
        self.assertEqual(self.set_day("09:00", "11:00").status_code, 200)
        self.assertEqual(self.set_day("14:00", "18:00").status_code, 200)
        self.assertEqual(self.set_day("11:00", "11:30").status_code, 409)  # winter only
        self.assertEqual(self.set_day("13:30", "14:00").status_code, 409)  # summer only

    def test_other_business_compared_across_the_end_of_the_week(self):
        Vendor.objects.filter(pk=self.vendor.pk).update(timezone="Asia/Tokyo")  # UTC+9
        self.second_job("UTC", "20:00", "22:00", weekday=6)  # Monday 05:00-07:00 in Tokyo
        self.assertEqual(self.set_day("06:00", "08:00").status_code, 409)
        self.assertEqual(self.set_day("07:00", "08:00").status_code, 200)

    def test_admin_rejects_overlap_with_another_business(self):
        self.second_job("Europe/Kyiv", "09:00", "13:00")
        res = self.admin_save((None, "12:00", "18:00", False))
        self.assertContains(res, "overlap with working hours at Second")
        self.assertEqual(self.admin_save((None, "13:00", "18:00", False)).status_code, 302)

    def change_timezone(self, value):
        mail.outbox.clear()
        with self.captureOnCommitCallbacks(execute=True):
            res = self.call(self.owner, "patch", "detail", self.vendor.pk, data={"timezone": value})
        self.assertEqual(res.status_code, 200, res.data)
        return mail.outbox

    def test_timezone_change_notifies_only_members_with_a_conflict(self):
        self.second_job("Europe/Kyiv", "09:00", "13:00")
        self.set_day("13:00", "18:00")
        self.hours(self.owner, member=self.owner_member, intervals=self.WEEK)
        self.assertEqual(self.change_timezone("Europe/Kyiv"), [])  # not a change
        self.assertEqual(self.change_timezone("America/New_York"), [])  # no overlap: 20:00 in Kyiv

        outbox = self.change_timezone("Asia/Tokyo")  # 13:00-18:00 there is a morning in Kyiv
        self.assertEqual([m.to for m in outbox], [["staff@example.com"]])
        self.assertIn("Salon", outbox[0].subject)
        self.assertIn("Asia/Tokyo", outbox[0].body)
        self.assertIn("Second", outbox[0].body)

    def test_mail_failure_does_not_undo_the_timezone_change(self):
        self.second_job("Europe/Kyiv", "09:00", "13:00")
        self.set_day("13:00", "18:00")
        with (
            patch("django.core.mail.backends.locmem.EmailBackend.send_messages", side_effect=OSError),
            self.assertLogs("django", "ERROR"),
        ):
            self.change_timezone("Asia/Tokyo")
        self.vendor.refresh_from_db()
        self.assertEqual(self.vendor.timezone, "Asia/Tokyo")

    def admin_save_vendor(self, **changes):
        """Submit the business's admin page and return the emails sent."""
        mail.outbox.clear()
        admin_user = CustomUser.objects.filter(is_superuser=True).first() or make_user(
            "admin", is_staff=True, is_superuser=True
        )
        self.client.force_login(admin_user)
        data = {
            "name": "Salon", "timezone": "Europe/Kyiv", "currency": "USD",
            "memberships-TOTAL_FORMS": 0, "memberships-INITIAL_FORMS": 0, **changes,
        }
        with self.captureOnCommitCallbacks(execute=True):
            res = self.client.post(reverse("admin:vendors_vendor_change", args=[self.vendor.pk]), data)
        self.assertEqual(res.status_code, 302)
        return mail.outbox

    def test_timezone_change_in_admin_notifies(self):
        self.second_job("Europe/Kyiv", "09:00", "13:00")
        self.set_day("13:00", "18:00")
        outbox = self.admin_save_vendor(timezone="Asia/Tokyo")
        self.assertEqual([m.to for m in outbox], [["staff@example.com"]])
        self.assertIn("is now Asia/Tokyo", outbox[0].body)

    def test_reactivation_notifies_only_members_with_a_conflict(self):
        self.set_day("09:00", "13:00")
        self.hours(self.owner, member=self.owner_member, intervals=self.WEEK)
        self.admin_save_vendor(decision="block", reason="Spam")
        self.second_job("Europe/Kyiv", "12:00", "18:00")  # allowed while Salon is closed
        self.assertEqual(self.admin_save_vendor(timezone="UTC"), [])  # still closed

        emails = {m.to[0]: m for m in self.admin_save_vendor(decision="open")}
        self.assertEqual(set(emails), {"owner@example.com", "staff@example.com"})
        body = emails["staff@example.com"].body
        self.assertIn("Salon is open again", body)
        self.assertIn("Second", body)
        self.assertNotIn("is now", body)
        self.assertEqual(self.admin_save_vendor(), [])

    def test_reactivation_without_a_conflict_is_silent(self):
        self.set_day("09:00", "13:00")
        self.admin_save_vendor(decision="block", reason="Spam")
        self.second_job("Europe/Kyiv", "13:00", "18:00")
        self.assertEqual([m.to for m in self.admin_save_vendor(decision="open")], [["owner@example.com"]])

    def test_time_off(self):
        args = ["time-off", self.vendor.pk, self.staff_member.pk]
        data = {"starts_at": "2027-01-04T00:00:00Z", "ends_at": "2027-01-11T00:00:00Z", "reason": "Holiday"}
        res = self.call(self.staff, "post", *args, data=data)
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(len(self.call(self.owner, "get", *args).data), 1)
        self.assertEqual(self.call(self.owner, "post", *args, data=data).status_code, 403)
        backwards = {"starts_at": data["ends_at"], "ends_at": data["starts_at"]}
        self.assertEqual(self.call(self.staff, "post", *args, data=backwards).status_code, 400)

        detail = ["time-off-detail", *args[1:], res.data["id"]]
        self.assertEqual(self.call(self.owner, "delete", *detail).status_code, 403)
        self.assertEqual(self.call(self.staff, "delete", *detail).status_code, 204)


class AccountDeletionTests(VendorTestCase):
    def test_owner_leaving_closes_the_business(self):
        delete_account(self.owner)
        self.vendor.refresh_from_db()
        self.assertFalse(self.vendor.is_active)
        self.assertFalse(VendorMember.objects.exists())

    def test_staff_leaving_keeps_the_business(self):
        other = Vendor.objects.create(name="Other", timezone="UTC", currency="USD")
        StaffInvitation.objects.create(vendor=other, email=self.staff.email)
        delete_account(self.staff)
        self.vendor.refresh_from_db()
        self.assertTrue(self.vendor.is_active)
        self.assertEqual(list(self.vendor.memberships.all()), [self.owner_member])
        self.assertFalse(StaffInvitation.objects.exists())
