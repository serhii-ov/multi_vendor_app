"""The platform's own work: complaints, blocking, and what administrators can and cannot do."""

import re
from datetime import timedelta

from django.contrib.auth.models import Permission
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from audit.models import AuditEvent
from bookings.models import Booking
from bookings.tests.test_emails import EmailTestCase
from complaints.models import Complaint
from users.models import CustomUser
from users.services import delete_account, export_account
from vendors.models import Vendor, VendorMember
from vendors.services import VendorError, apply_retention_rules, create_vendor, transfer_ownership
from vendors.tests.test_vendors import make_user


@override_settings(COMPANY_REVIEW_EMAIL="check@site.test", FRONTEND_URL="https://site.test")
class PlatformTestCase(EmailTestCase):
    def as_admin(self, user=None):
        self.client.force_authenticate(None)
        self.client.force_login(user or CustomUser.objects.filter(is_superuser=True).first() or make_user(
            "root", is_staff=True, is_superuser=True))

    def helper(self, *permissions):
        user = make_user("helper", is_staff=True)
        user.user_permissions.set(Permission.objects.filter(codename__in=permissions))
        return user

    def admin_post(self, obj, by=None, **changes):
        """Submit the admin page of `obj` as a browser would, with `changes`."""
        self.as_admin(by)
        url = reverse(f"admin:{obj._meta.app_label}_{obj._meta.model_name}_change", args=[obj.pk])
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        forms = [page.context["adminform"].form]
        for inline in page.context["inline_admin_formsets"]:
            forms += [inline.formset.management_form, *inline.formset.forms]
        data = {}
        for field in (field for form in forms for field in form):
            value = field.value()
            if value is True:
                value = "on"
            if value is not None and value is not False and field.name != "avatar":
                data[field.html_name] = value
        res = self.client.post(url, {**data, **changes})
        self.client.logout()
        obj.refresh_from_db()
        return res

    def saved(self, *args, **changes):
        res = self.admin_post(*args, **changes)
        self.assertEqual(res.status_code, 302, re.findall(r'errorlist.*?</ul>', res.content.decode(), re.DOTALL))

    def public_status(self):
        self.client.force_authenticate(None)
        return self.client.get(reverse("public-vendor", args=[self.vendor.pk])).status_code


class BlockBusinessTests(PlatformTestCase):
    def test_block_and_open(self):
        booking = self.booked()
        self.assertEqual(self.admin_post(self.vendor, decision="block").status_code, 200)  # no reason
        emails = self.sent(self.saved, self.vendor, decision="block", reason="Takes money and does not come")
        self.assertEqual(set(emails), {self.owner.email, self.customer.email, self.staff.email})
        self.assertIn("Reason: Takes money", emails[self.owner.email].body)
        self.assertNotIn("Takes money", emails[self.customer.email].body)
        booking.refresh_from_db()
        self.assertEqual((booking.status, self.vendor.is_active, self.public_status()), ("cancelled", False, 404))
        self.assertIsNotNone(self.vendor.blocked_at)
        self.assertFalse(AuditEvent.objects.filter(vendor=self.vendor, actor__is_superuser=True).exists())
        self.assertEqual(self.admin_post(self.vendor, decision="block", reason="x").status_code, 200)  # already

        emails = self.sent(self.saved, self.vendor, decision="open")
        self.assertIn("is open again", emails[self.owner.email].body)
        self.assertEqual((self.vendor.blocked_at, self.vendor.block_reason, self.public_status()), (None, "", 200))

    def test_owner_gets_no_other_business(self):
        other = Vendor.objects.create(name="Other", timezone="UTC", currency="USD")
        boss = VendorMember.objects.create(vendor=other, user=self.stranger, role="owner")
        member = VendorMember.objects.create(vendor=other, user=self.owner)
        self.saved(self.vendor, decision="block", reason="Spam")
        data = {"name": "Again", "timezone": "UTC", "currency": "USD"}
        for action in (lambda: create_vendor(self.owner, data), lambda: transfer_ownership(boss, member)):
            with self.assertRaises(VendorError) as caught:
                action()
            self.assertEqual(caught.exception.code, "owner_blocked")
        create_vendor(self.staff, data)  # the team did nothing wrong
        self.saved(self.vendor, decision="open")
        create_vendor(self.owner, data)

    def test_cannot_open_without_an_owner(self):
        self.saved(self.vendor, decision="block", reason="Spam")
        delete_account(self.owner)
        self.assertContains(self.admin_post(self.vendor, decision="open"), "It has no owner")


class BlockPersonTests(PlatformTestCase):
    def test_owner(self):
        """Nobody can book at a business whose owner is blocked."""
        booking = self.booked()
        self.saved(self.owner, decision="block", reason="Fraud")
        self.vendor.refresh_from_db()
        booking.refresh_from_db()
        self.assertEqual((self.owner.is_active, self.vendor.is_active, booking.status), (False, False, "cancelled"))
        self.assertContains(self.admin_post(self.vendor, decision="open"), "Its owner is blocked")
        self.saved(self.owner, decision="open")
        self.vendor.refresh_from_db()
        self.assertEqual((self.owner.is_active, self.vendor.is_active), (True, False))  # its own decision
        self.saved(self.vendor, decision="open")

    def test_bookings_of_customer_and_staff(self):
        for person, side in ((self.customer, "customer"), (self.staff, "business")):
            with self.subTest(side):
                booking = self.booked("10:00" if side == "customer" else "11:00")
                self.saved(person, decision="block", reason="Abuse")
                booking.refresh_from_db()
                self.assertEqual((booking.status, booking.cancelled_by), ("cancelled", side))
                self.assertFalse(AuditEvent.objects.filter(action="booking.cancelled", actor=person).exists())
                self.saved(person, decision="open")

    def test_email_says_why(self):
        emails = self.sent(self.saved, self.customer, decision="block", reason="Abuse")
        self.assertEqual(list(emails), [self.customer.email])
        self.assertIn("Reason: Abuse", emails[self.customer.email].body)

    def test_deleted_account_stays_deleted(self):
        delete_account(self.customer)
        self.assertContains(self.admin_post(self.customer, decision="open"), "This account was deleted")

    def test_not_yourself(self):
        self.as_admin()
        root = CustomUser.objects.get(is_superuser=True)
        page = self.client.get(reverse("admin:users_customuser_change", args=[root.pk]))
        self.assertNotContains(page, 'name="decision"')


class AdminLimitsTests(PlatformTestCase):
    def test_team_rules_cannot_be_skipped(self):
        owner = VendorMember.objects.get(user=self.owner, vendor=self.vendor)
        self.saved(owner, role="staff", job_title="Boss")
        self.assertEqual((owner.role, owner.job_title), ("owner", "Boss"))
        self.as_admin()
        for obj in (self.staff_member, self.staff, self.vendor):
            url = reverse(f"admin:{obj._meta.app_label}_{obj._meta.model_name}_delete", args=[obj.pk])
            self.assertEqual(self.client.post(url, {"post": "yes"}).status_code, 403)
            self.assertTrue(type(obj).objects.filter(pk=obj.pk).exists())
        self.client.post(reverse("admin:users_customuser_changelist"), {
            "action": "delete_selected", "_selected_action": [self.staff.pk], "post": "yes"})
        self.assertTrue(VendorMember.objects.filter(pk=self.staff_member.pk).exists())

    def test_add_an_owner_to_a_business_without_one(self):
        vendor = Vendor.objects.create(name="Empty", timezone="UTC", currency="USD")
        self.saved(vendor, **{
            "memberships-TOTAL_FORMS": 1, "memberships-0-user": self.stranger.pk, "memberships-0-role": "owner"})
        self.assertEqual(vendor.memberships.get().user, self.stranger)

    def test_helper_cannot_get_more_rights(self):
        helper = self.helper("view_customuser", "change_customuser", "delete_customuser", "change_group", "view_group")
        root = make_user("boss", is_staff=True, is_superuser=True)
        self.saved(self.staff, by=helper, first_name="New", is_superuser="on", is_staff="on")
        self.assertEqual((self.staff.first_name, self.staff.is_superuser, self.staff.is_staff), ("New", False, False))
        self.saved(self.customer, by=helper, decision="block", reason="Abuse")
        self.assertFalse(self.customer.is_active)
        self.as_admin(helper)
        for person in (root, helper):
            url = reverse("admin:users_customuser_change", args=[person.pk])
            self.assertEqual(self.client.get(url).status_code, 200)
            self.assertEqual(self.client.post(url, {"email": "x@example.com"}).status_code, 403)
            self.assertEqual(self.client.get(
                reverse("admin:auth_user_password_change", args=[person.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("admin:auth_group_changelist")).status_code, 403)

    def test_view_only(self):
        self.as_admin(self.helper("view_customuser", "view_vendor", "view_complaint"))
        complaint = Complaint.objects.create(vendor=self.vendor, reason="other", text="x")
        for obj in (self.owner, self.vendor, complaint):
            url = reverse(f"admin:{obj._meta.app_label}_{obj._meta.model_name}_change", args=[obj.pk])
            page = self.client.get(url)
            self.assertEqual(page.status_code, 200)
            self.assertNotContains(page, 'name="_save"')

    def test_find_a_booking(self):
        booking = self.booked()
        CustomUser.objects.filter(pk=self.customer.pk).update(first_name="Olha", last_name="Koval")
        self.as_admin()
        url = reverse("admin:bookings_booking_changelist")
        for query, found in [("Olha Koval", 1), ("+380507770001", 1), ("050 777 00 01", 1), (str(booking.pk), 1),
                             ("Ivan", 0), (self.staff.email, 1)]:
            self.assertEqual(self.client.get(url, {"q": query}).context["cl"].result_count, found, query)
        self.assertContains(
            self.client.get(reverse("admin:bookings_booking_change", args=[booking.pk])), "+380507770001")
        Booking.objects.update(customer=None, guest_name="Ann", guest_phone="+380671112233")
        self.assertEqual(self.client.get(url, {"q": "0671112233"}).context["cl"].result_count, 1)
        vendors = self.client.get(reverse("admin:vendors_vendor_changelist"), {"q": self.owner.email})
        self.assertEqual(vendors.context["cl"].result_count, 1)


class ComplaintTests(PlatformTestCase):
    def complain(self, user=None, **data):
        self.client.force_authenticate(user)
        return self.client.post(
            reverse("complaints", args=[self.vendor.pk]), {"reason": "offensive", "text": "Rude page", **data},
            format="json")

    def test_without_a_login(self):
        self.assertEqual(list(self.complain().data), ["email"])
        emails = self.sent(self.complain, email="ann@example.com")
        self.assertEqual(list(emails), ["check@site.test"])
        self.assertRegex(emails["check@site.test"].body, r"https://site\.test/admin/complaints/complaint/.+/change/")
        self.assertEqual(Complaint.objects.get().email, "ann@example.com")

    def test_with_a_login(self):
        self.assertEqual(self.complain(self.customer, email="other@example.com").status_code, 201)
        complaint = Complaint.objects.get()
        self.assertEqual((complaint.reporter, complaint.email), (self.customer, ""))
        self.assertEqual(export_account(self.customer)["complaints"][0]["text"], "Rude page")

    def test_what_is_refused(self):
        for data in ({"text": " "}, {"text": "x" * 2001}, {"reason": "bad"}):
            self.assertEqual(self.complain(self.customer, **data).status_code, 400)
        Vendor.objects.filter(pk=self.vendor.pk).update(is_active=False)
        self.assertEqual(self.complain(self.customer).status_code, 404)

    def test_limit(self):
        codes = [self.complain(self.customer).status_code for _ in range(6)]
        self.assertEqual(codes, [201] * 5 + [429])

    def test_deal_with_it(self):
        self.complain(self.customer)
        complaint = Complaint.objects.get()
        self.as_admin()
        url = reverse("admin:complaints_complaint_changelist")
        self.assertEqual(self.client.get(url, {"check": "yes"}).context["cl"].result_count, 1)
        self.saved(complaint, note="Blocked", is_closed="on")
        self.assertEqual((complaint.note, complaint.closed_at is not None), ("Blocked", True))
        self.as_admin()
        self.assertEqual(self.client.get(url, {"check": "yes"}).context["cl"].result_count, 0)
        old = timezone.now() - timedelta(days=366)
        Complaint.objects.update(closed_at=old)
        Complaint.objects.create(vendor=self.vendor, reason="other", text="open", created_at=old)
        apply_retention_rules()
        self.assertEqual(Complaint.objects.get().text, "open")

    def test_frontend_has_the_same_reasons(self):
        with open("frontend/src/pages/ReportBusiness.tsx") as file:
            options = re.search(r"REASONS.*?= \[(.*?)\n\];", file.read(), re.DOTALL).group(1)
        self.assertEqual([row for row in re.findall(r'\["(\w*)", "(.*?)"\]', options) if row[0]],
                         [(value, str(label)) for value, label in Complaint.Reason.choices])
