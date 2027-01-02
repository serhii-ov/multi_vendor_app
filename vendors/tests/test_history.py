import tempfile
from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone

from audit.models import AuditEvent
from users.services import delete_account
from vendors.models import StaffInvitation, TimeOff, Vendor, VendorMember
from vendors.services import apply_retention_rules, close_vendor

from .test_roles import RoleTestCase


def ago(days):
    return timezone.now() - timedelta(days=days)


class HistoryTests(RoleTestCase):
    def history(self, user=None):
        return self.call(user or self.owner, "get", "history", self.vendor.pk)

    def test_changes_are_recorded(self):
        vendor, staff = self.vendor.pk, self.staff_member.pk
        self.call(self.admin, "patch", "detail", vendor,
                  data={"timezone": "UTC", "description": "long", "name": "Salon"})
        res = self.call(self.admin, "post", "invitations", vendor, data={"email": "x@example.com"})
        self.call(self.owner, "delete", "invitation", vendor, res.data["id"])
        self.call(self.owner, "patch", "member", vendor, staff, data={"job_title": "Boss"})
        self.call(self.owner, "put", "member-role", vendor, staff, data={"role": "admin"})
        self.call(self.owner, "put", "member-role", vendor, staff, data={"role": "admin"})  # no change
        self.call(self.owner, "post", "member-suspend", vendor, staff)
        self.call(self.owner, "post", "member-restore", vendor, staff)
        self.call(self.staff, "delete", "member", vendor, staff)
        self.call(self.owner, "delete", "member", vendor, self.admin_member.pk)

        events = self.history().data["results"][::-1]
        self.assertEqual([e["action"] for e in events], [
            "vendor.updated", "invitation.sent", "invitation.cancelled", "member.title_changed",
            "member.role_changed", "member.suspended", "member.restored", "member.left",
            "member.removed",
        ])
        self.assertEqual(events[0]["actor_name"], "Admin Doe")
        self.assertEqual(events[0]["details"]["changes"],
                         {"timezone": ["Europe/Kyiv", "UTC"], "description": None})
        self.assertEqual((events[4]["target_name"], events[4]["details"]),
                         ("Staff Doe", {"old": "staff", "new": "admin"}))

    def test_rejected_changes_are_not_recorded(self):
        self.call(self.staff, "post", "member-suspend", self.vendor.pk, self.admin_member.pk)
        self.call(self.owner, "delete", "member", self.vendor.pk, self.owner_member.pk)
        self.assertFalse(AuditEvent.objects.exists())

    def test_invitation_and_transfer(self):
        for answer in ("invitation-decline", "invitation-accept"):
            self.call(self.owner, "post", "invitations", self.vendor.pk, data={"email": self.stranger.email})
            invitation = StaffInvitation.objects.get()
            self.call(self.stranger, "post", answer, invitation.pk)
        self.call(self.owner, "post", "transfer-ownership", self.vendor.pk,
                  data={"member_id": self.staff_member.pk, "password": "pass-phrase"})
        events = self.history(self.staff).data["results"]
        self.assertEqual([(e["action"], e["actor_name"]) for e in events], [
            ("ownership.transferred", "Owner Doe"), ("invitation.accepted", "Stranger Doe"),
            ("invitation.sent", "Owner Doe"), ("invitation.declined", None),
            ("invitation.sent", "Owner Doe"),
        ])

    def test_access(self):
        codes = [self.history(u).status_code for u in (self.owner, self.admin, self.staff, self.stranger)]
        self.assertEqual(codes, [200, 200, 403, 404])
        codes = [self.call(u, "post", "export", self.vendor.pk).status_code
                 for u in (self.owner, self.admin, self.staff, self.stranger)]
        self.assertEqual(codes, [200, 403, 403, 404])

    def test_deleted_account_is_anonymous(self):
        delete_account(self.staff)
        event = self.history().data["results"][0]
        self.assertEqual((event["action"], event["actor_name"]), ("member.left", "Deleted user"))

    def test_export(self):
        self.staff_member.working_hours.create(weekday=0, start_time="09:00", end_time="13:00")
        res = self.call(self.owner, "post", "export", self.vendor.pk)
        self.assertEqual(res.data["business"]["name"], "Salon")
        self.assertEqual(len(res.data["team"]), 3)
        self.assertIn("09:00", res.content.decode())
        self.assertNotIn(self.staff.email, res.content.decode())


class RetentionTests(RoleTestCase):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()  # never touch the real photos
        self.addCleanup(folder.cleanup)
        media = override_settings(MEDIA_ROOT=folder.name)
        media.enable()
        self.addCleanup(media.disable)

    def test_rules(self):
        def invite(email, days):
            row = StaffInvitation.objects.create(vendor=self.vendor, email=email)
            StaffInvitation.objects.filter(pk=row.pk).update(created_at=ago(days))

        invite("old@example.com", 31)
        invite("new@example.com", 29)
        for days in (400, 300):
            self.staff_member.time_off.create(starts_at=ago(days + 1), ends_at=ago(days))
        for action, days in [("account.login", 181), ("account.login", 179),
                             ("vendor.updated", 731), ("vendor.updated", 729)]:
            AuditEvent.objects.create(action=action, created_at=ago(days))
        closed = {}
        for days in (366, 364):
            closed[days] = Vendor.objects.create(
                name="Old", description="d", timezone="UTC", currency="USD", is_active=False)
            Vendor.objects.filter(pk=closed[days].pk).update(closed_at=ago(days))
            VendorMember.objects.create(vendor=closed[days], user=self.staff)

        out = StringIO()
        call_command("apply_retention_rules", dry_run=True, stdout=out)
        self.assertIn("past time off: 1", out.getvalue())
        self.assertEqual(TimeOff.objects.count(), 2)

        expected = {
            "expired sign-ups": 0, "contact changes": 0, "SMS counters": 0, "phone numbers in past bookings": 0, "closed complaints": 0, "unused photos": 0, "unanswered invitations": 1, "past time off": 1,
            "closed businesses erased": 1, "account activity": 1, "business history": 1,
        }
        self.assertEqual(apply_retention_rules(), expected)
        self.assertEqual(apply_retention_rules(), dict.fromkeys(expected, 0))
        self.assertEqual(StaffInvitation.objects.get().email, "new@example.com")
        self.assertEqual(AuditEvent.objects.count(), 2)
        erased = Vendor.objects.get(pk=closed[366].pk)
        self.assertEqual((erased.name, erased.description, erased.memberships.count()),
                         ("Closed business", "", 0))
        self.assertEqual(closed[364].memberships.count(), 1)
        self.vendor.refresh_from_db()
        self.assertEqual(self.vendor.memberships.count(), 3)

    def test_old_invitation_does_not_work_even_before_cleanup(self):
        def invite():
            return self.call(self.owner, "post", "invitations", self.vendor.pk, data={"email": self.stranger.email})

        invite()
        StaffInvitation.objects.update(created_at=ago(31))
        old = StaffInvitation.objects.get()
        self.assertEqual(self.call(self.stranger, "get", "my-invitations").data, [])
        self.assertEqual(self.call(self.stranger, "post", "invitation-accept", old.pk).status_code, 404)
        self.assertEqual(self.call(self.owner, "get", "invitations", self.vendor.pk).data, [])
        self.assertEqual(invite().status_code, 201)  # can be invited again

    def test_reopening_clears_the_closing_date(self):
        close_vendor(self.vendor)
        self.assertIsNotNone(self.vendor.closed_at)
        self.vendor.is_active = True
        self.vendor.save()
        self.assertIsNone(self.vendor.closed_at)
