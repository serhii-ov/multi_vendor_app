import re
from pathlib import Path

from django.conf import settings
from django.core import mail
from django.test import override_settings
from django.urls import reverse

from common.validators import COUNTRIES
from users.models import CustomUser
from vendors.models import Vendor, VendorVerification
from vendors.services import close_vendor

from .test_roles import RoleTestCase

COMPANY = {
    "legal_name": " Salon   LLC ", "country": "ua", "registration_number": "12 34-56.78 a",
    "address": "Main St 1, Kyiv",
}


@override_settings(COMPANY_REVIEW_EMAIL="review@example.com", FRONTEND_URL="https://site.test")
class VerificationTests(RoleTestCase):
    def submit(self, user=None, **changes):
        with self.captureOnCommitCallbacks(execute=True):
            return self.call(user or self.owner, "put", "verification", self.vendor.pk,
                             data={**COMPANY, **changes})

    def get(self, user):
        return self.call(user, "get", "verification", self.vendor.pk)

    def is_verified(self):
        return self.call(self.staff, "get", "detail", self.vendor.pk).data["vendor"]["is_verified"]

    def review(self, decision, note="", seen=None):
        """Through the real admin page."""
        self.client.force_authenticate(None)
        if not CustomUser.objects.filter(is_superuser=True).exists():
            CustomUser.objects.create_superuser("root@example.com", "x", first_name="R", last_name="T")
        self.client.force_login(CustomUser.objects.get(is_superuser=True))
        row = VendorVerification.objects.get(vendor=self.vendor)
        url = reverse("admin:vendors_vendorverification_change", args=[row.pk])
        self.page = self.client.get(url)
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(url, {
                "decision": decision, "review_note": note,
                "seen": seen or row.submitted_at.isoformat(),
            })

    def test_submit_and_approve(self):
        self.assertEqual(self.get(self.owner).data["status"], "not_submitted")
        res = self.submit()
        self.assertEqual((res.status_code, res.data["status"]), (200, "pending"), res.data)
        self.assertEqual((res.data["legal_name"], res.data["country"], res.data["registration_number"]),
                         ("Salon LLC", "UA", "12345678A"))
        self.assertFalse(self.is_verified())

        self.assertEqual(self.review("approve").status_code, 302)
        self.assertTrue(self.is_verified())
        self.assertTrue(self.call(self.owner, "get", "list").data[0]["vendor"]["is_verified"])
        self.assertEqual([m.to[0] for m in mail.outbox], ["review@example.com", self.owner.email])
        events = self.call(self.owner, "get", "history", self.vendor.pk).data["results"]
        self.assertEqual([(e["action"], e["actor_name"]) for e in events],
                         [("company.approved", None), ("company.submitted", "Owner Doe")])

    def test_reject_needs_a_reason_and_can_be_sent_again(self):
        self.submit()
        self.assertContains(self.review("reject"), "reason")
        self.assertEqual(self.review("reject", "Wrong number").status_code, 302)
        self.assertIn("Wrong number", mail.outbox[-1].body)
        data = self.get(self.admin).data
        self.assertEqual((data["status"], data["review_note"]), ("rejected", "Wrong number"))
        res = self.submit(registration_number="999")
        self.assertEqual((res.data["status"], res.data["review_note"]), ("pending", ""))

    def test_changed_details_lose_the_badge(self):
        self.submit()
        self.review("approve")
        self.submit(legal_name="Other LLC")
        self.assertFalse(self.is_verified())

    def rename(self, name, user=None):
        with self.captureOnCommitCallbacks(execute=True):
            return self.call(user or self.owner, "patch", "detail", self.vendor.pk, data={"name": name})

    def test_renamed_business_loses_the_badge_until_reviewed_again(self):
        self.submit()
        self.review("approve")
        mail.outbox.clear()
        res = self.rename("Famous Brand", self.admin)
        self.assertEqual((res.status_code, res.data["vendor"]["is_verified"]), (200, False))
        self.assertFalse(self.is_verified())
        data = self.get(self.owner).data
        self.assertEqual((data["status"], data["reviewed_at"]), ("pending", None))
        self.assertEqual([m.to for m in mail.outbox], [["review@example.com"]])
        self.rename("Famous Brand 2")  # still waiting: no second email
        self.assertEqual(len(mail.outbox), 1)
        self.review("approve")
        self.assertTrue(self.is_verified())

    def test_other_edits_keep_the_badge(self):
        self.submit()
        self.review("approve")
        name = Vendor.objects.get(pk=self.vendor.pk).name
        res = self.call(self.owner, "patch", "detail", self.vendor.pk,
                        data={"name": f" {name} ", "description": "Text", "currency": "EUR"})
        self.assertTrue(res.data["vendor"]["is_verified"])
        self.assertTrue(self.is_verified())

    def test_rename_does_not_reopen_a_rejected_review(self):
        self.submit()
        self.review("reject", "Wrong number")
        self.rename("Other")
        data = self.get(self.owner).data
        self.assertEqual((data["status"], data["review_note"]), ("rejected", "Wrong number"))

    def test_reviewer_cannot_approve_a_business_renamed_meanwhile(self):
        self.submit()
        seen = VendorVerification.objects.get().submitted_at.isoformat()
        self.rename("Famous Brand")
        self.assertContains(self.review("approve", seen=seen), "changed")
        self.assertFalse(self.is_verified())

    def test_reviewer_cannot_approve_details_changed_meanwhile(self):
        self.submit()
        seen = VendorVerification.objects.get().submitted_at.isoformat()
        self.submit(legal_name="Other LLC")
        self.assertContains(self.review("approve", seen=seen), "changed")
        self.assertFalse(self.is_verified())

    def test_reviewer_sees_other_businesses_of_the_company(self):
        self.submit()
        VendorVerification.objects.create(
            vendor=Vendor.objects.create(name="Copycat", timezone="UTC", currency="USD"),
            legal_name="Salon LLC", country="UA", registration_number="12345678A", address="x",
        )
        self.review("approve")
        self.assertContains(self.page, "Copycat")

    def test_access(self):
        codes = [(self.get(u).status_code, self.submit(u).status_code)
                 for u in (self.owner, self.admin, self.staff, self.stranger)]
        self.assertEqual(codes, [(200, 200), (200, 403), (403, 403), (404, 404)])

    def test_invalid_and_read_only_fields(self):
        res = self.submit(country="XX", registration_number="--", legal_name="", address="")
        self.assertEqual(set(res.data), {"country", "registration_number", "legal_name", "address"})
        self.assertEqual(self.submit(status="approved").data["status"], "pending")
        self.call(self.owner, "patch", "detail", self.vendor.pk, data={"is_verified": True})
        self.assertFalse(self.is_verified())

    def test_closing_the_business_deletes_the_details(self):
        self.submit()
        close_vendor(self.vendor)
        self.assertFalse(VendorVerification.objects.exists())

    def test_frontend_has_the_same_countries(self):
        source = (Path(settings.BASE_DIR) / "frontend/src/options.ts").read_text()
        codes = re.search(r'COUNTRY_CODES = \(([^)]*)\)', source).group(1)
        self.assertEqual(set(re.findall(r"\b[A-Z]{2}\b", codes)), COUNTRIES)

    def test_links_in_emails(self):
        self.submit()
        row = VendorVerification.objects.get()
        self.assertIn(f"https://site.test/admin/vendors/vendorverification/{row.pk}/change/", mail.outbox[0].body)
        self.review("approve")
        self.assertIn(f"https://site.test/businesses/{self.vendor.pk}", mail.outbox[1].body)
