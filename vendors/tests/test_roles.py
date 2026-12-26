from django.core import mail
from django.test import override_settings

from users.services import delete_account
from vendors.models import Vendor, VendorMember

from vendors.services import VendorError, close_vendor, update_vendor

from .test_vendors import VendorTestCase, make_user

MONDAY = {"weekday": 0, "start_time": "09:00", "end_time": "13:00"}


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class RoleTestCase(VendorTestCase):
    def setUp(self):
        super().setUp()
        self.admin = make_user("admin")
        self.admin_member = self.join(self.admin, "admin")
        self.owner.set_password("pass-phrase")
        self.owner.save()

    def member_call(self, user, method, name, member, *args, data=None):
        return self.call(user, method, name, self.vendor.pk, member.pk, *args, data=data)

    def role(self, member):
        return VendorMember.objects.get(pk=member.pk).role


class AdminRoleTests(RoleTestCase):
    def test_admin_runs_the_business(self):
        vendor = self.vendor.pk
        self.assertEqual(self.call(self.admin, "patch", "detail", vendor, data={"name": "New"}).status_code, 200)
        res = self.call(self.admin, "post", "invitations", vendor, data={"email": "x@example.com"})
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(self.call(self.admin, "get", "invitations", vendor).status_code, 200)
        self.assertEqual(
            self.call(self.admin, "delete", "invitation", vendor, res.data["id"]).status_code, 204)
        for member in (self.staff_member, self.owner_member):
            self.assertEqual(self.member_call(self.admin, "get", "working-hours", member).status_code, 200)
        self.assertEqual(self.member_call(
            self.admin, "put", "working-hours", self.staff_member, data={"intervals": []}).status_code, 403)
        for member in (self.staff_member, self.admin_member):
            self.assertEqual(self.member_call(
                self.admin, "patch", "member", member, data={"job_title": "T"}).status_code, 200)
        self.assertEqual(self.member_call(self.admin, "delete", "member", self.staff_member).status_code, 204)
        self.assertEqual(self.member_call(self.admin, "delete", "member", self.admin_member).status_code, 204)

    def test_admin_cannot_touch_owner_or_other_admins(self):
        other = self.join(self.stranger, "admin")
        for member in (self.owner_member, other):
            for method, name, data in [
                ("patch", "member", {"job_title": "T"}), ("delete", "member", None),
                ("post", "member-suspend", None), ("post", "member-restore", None),
            ]:
                res = self.member_call(self.admin, method, name, member, data=data)
                self.assertEqual(res.status_code, 403, (name, method))

    def test_only_owner_changes_roles(self):
        for user in (self.admin, self.staff):
            res = self.member_call(user, "put", "member-role", self.staff_member, data={"role": "admin"})
            self.assertEqual(res.status_code, 403)
        for role in ("admin", "staff"):
            res = self.member_call(self.owner, "put", "member-role", self.staff_member, data={"role": role})
            self.assertEqual((res.status_code, res.data["role"]), (200, role))

    def test_role_endpoint_cannot_make_or_demote_an_owner(self):
        res = self.member_call(self.owner, "put", "member-role", self.staff_member, data={"role": "owner"})
        self.assertEqual(res.status_code, 400)
        res = self.member_call(self.owner, "put", "member-role", self.owner_member, data={"role": "staff"})
        self.assertEqual((res.status_code, res.data["code"]), (409, "is_owner"))


class StaleSaveTests(RoleTestCase):
    def test_edit_does_not_undo_other_changes_or_reopen(self):
        stale = Vendor.objects.get(pk=self.vendor.pk)
        update_vendor(self.vendor, {"name": "New"})
        update_vendor(stale, {"description": "Text"})
        stale.refresh_from_db()
        self.assertEqual((stale.name, stale.description), ("New", "Text"))
        in_flight = Vendor.objects.get(pk=self.vendor.pk)
        close_vendor(stale)
        self.assertRaises(VendorError, update_vendor, in_flight, {"name": "Late"})
        self.assertFalse(Vendor.objects.get(pk=stale.pk).is_active)


class SuspensionTests(RoleTestCase):
    def suspend(self, user=None, member=None):
        return self.member_call(user or self.owner, "post", "member-suspend", member or self.staff_member)

    def restore(self):
        with self.captureOnCommitCallbacks(execute=True):
            return self.member_call(self.owner, "post", "member-restore", self.staff_member)

    def set_hours(self, vendor, member):
        return self.call(self.staff, "put", "working-hours", vendor.pk, member.pk, data={"intervals": [MONDAY]})

    def test_suspended_member_has_no_access_until_restored(self):
        self.set_hours(self.vendor, self.staff_member)
        res = self.suspend(self.admin)
        self.assertEqual((res.status_code, res.data["is_suspended"]), (200, True))
        for name, args in [("detail", []), ("members", []), ("working-hours", [self.staff_member.pk])]:
            self.assertEqual(self.call(self.staff, "get", name, self.vendor.pk, *args).status_code, 403)
        self.assertTrue(self.call(self.staff, "get", "list").data[0]["is_suspended"])

        res = self.restore()
        self.assertEqual((res.status_code, res.data["is_suspended"]), (200, False))
        self.assertEqual(self.call(self.staff, "get", "detail", self.vendor.pk).status_code, 200)
        self.assertEqual(self.staff_member.working_hours.count(), 1)
        self.assertEqual(mail.outbox, [])

    def test_suspended_admin_loses_admin_rights(self):
        self.suspend(member=self.admin_member)
        self.assertEqual(self.suspend(self.admin).status_code, 403)

    def test_only_managers_see_suspended_members(self):
        other = self.join(self.stranger)
        self.suspend(member=other)
        count = lambda user: len(self.call(user, "get", "members", self.vendor.pk).data)
        self.assertEqual([count(self.owner), count(self.admin), count(self.staff)], [4, 4, 3])

    def test_staff_cannot_suspend_and_owner_cannot_be_suspended(self):
        self.assertEqual(self.suspend(self.staff, self.admin_member).status_code, 403)
        self.assertEqual(self.suspend(self.owner, self.owner_member).status_code, 403)

    def test_hours_do_not_block_another_business_but_conflict_is_reported_later(self):
        self.set_hours(self.vendor, self.staff_member)
        self.suspend()
        second = Vendor.objects.create(name="Second", timezone="Europe/Kyiv", currency="UAH")
        member = VendorMember.objects.create(vendor=second, user=self.staff)
        self.assertEqual(self.set_hours(second, member).status_code, 200)
        self.restore()
        self.assertEqual([m.to for m in mail.outbox], [[self.staff.email]])
        self.assertIn("Second", mail.outbox[0].body)
        self.assertIn("access", mail.outbox[0].body)


class TransferTests(RoleTestCase):
    def transfer(self, user=None, member=None, password="pass-phrase"):
        with self.captureOnCommitCallbacks(execute=True):
            return self.call(user or self.owner, "post", "transfer-ownership", self.vendor.pk,
                             data={"member_id": (member or self.staff_member).pk, "password": password})

    def test_transfer(self):
        res = self.transfer()
        self.assertEqual((res.status_code, res.data["role"]), (200, "admin"), res.data)
        self.assertEqual((self.role(self.owner_member), self.role(self.staff_member)), ("admin", "owner"))
        self.assertCountEqual([m.to[0] for m in mail.outbox], [self.owner.email, self.staff.email])
        self.assertEqual(self.transfer(member=self.admin_member).status_code, 403)

        # The business now survives the old owner's account
        delete_account(self.owner)
        self.assertEqual(self.call(self.staff, "get", "detail", self.vendor.pk).status_code, 200)

    def test_rejected(self):
        self.assertIn("password", self.transfer(password="wrong").data)
        self.assertEqual(self.transfer(self.admin).status_code, 403)
        self.assertEqual(self.transfer(member=self.owner_member).data["code"], "is_owner")
        VendorMember.objects.filter(pk=self.staff_member.pk).update(suspended_at="2026-01-01T00:00Z")
        self.assertEqual(self.transfer().data["code"], "suspended")
        self.assertEqual(self.role(self.owner_member), "owner")
        self.assertEqual(mail.outbox, [])

    def test_new_owner_must_be_a_verified_member(self):
        elsewhere = VendorMember.objects.create(
            vendor=Vendor.objects.create(name="Other", timezone="UTC", currency="USD"), user=self.stranger)
        self.assertEqual(self.transfer(member=elsewhere).status_code, 404)
        unverified = self.join(make_user("new", is_phone_verified=False))
        self.assertEqual(self.transfer(member=unverified).data["code"], "not_verified")
