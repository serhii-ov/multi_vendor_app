from django.urls import reverse
from django.utils import timezone

from services.models import Service
from vendors.models import Vendor, VendorMember, VendorVerification
from vendors.services import close_vendor

from .test_services import ServiceTestCase


class PublicPageTests(ServiceTestCase):
    def page(self, vendor=None, **headers):
        self.client.force_authenticate(None)
        return self.client.get(reverse("public-vendor", args=[(vendor or self.vendor).pk]), **headers)

    def test_exactly_the_public_fields(self):
        """Fails when a field is added: first decide whether the whole world may see it."""
        self.create(provider_ids=[self.staff_member.pk])
        res = self.page()
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(set(res.data), {
            "id", "name", "description", "email", "phone_number", "address", "timezone", "currency",
            "is_verified", "services", "staff",
        })
        self.assertEqual(set(res.data["services"][0]), {
            "id", "name", "description", "category", "duration_minutes", "price", "provider_ids"})
        self.assertEqual([dict(s) for s in res.data["staff"]], [
            {"id": str(self.staff_member.pk), "full_name": "Staff Doe", "avatar": None, "job_title": ""}])
        self.assertNotIn(self.staff.email, res.content.decode())

    def test_contacts_and_badge(self):
        Vendor.objects.filter(pk=self.vendor.pk).update(email="hi@salon.test", phone_number="+380501234567", address="Khreshchatyk 1")
        company = VendorVerification.objects.create(
            vendor=self.vendor, legal_name="Secret LLC", country="UA", registration_number="1", address="X")
        res = self.page()
        self.assertEqual(
            (res.data["email"], res.data["phone_number"], res.data["address"], res.data["is_verified"]),
            ("hi@salon.test", "+380501234567", "Khreshchatyk 1", False))
        company.status = company.Status.APPROVED
        company.save()
        res = self.page()
        self.assertTrue(res.data["is_verified"])
        self.assertNotIn("Secret", res.content.decode())

    def test_hidden_services_and_their_staff_are_not_shown(self):
        self.create(provider_ids=[self.staff_member.pk], is_hidden=True)
        self.create(name="Shave", provider_ids=[self.owner_member.pk])
        res = self.page()
        self.assertEqual([s["name"] for s in res.data["services"]], ["Shave"])
        self.assertEqual([s["full_name"] for s in res.data["staff"]], ["Owner Doe"])

    def test_people_who_cannot_be_booked_are_not_shown(self):
        self.create(provider_ids=[self.staff_member.pk, self.admin_member.pk])
        VendorMember.objects.filter(pk=self.staff_member.pk).update(suspended_at=timezone.now())
        self.admin.is_active = False
        self.admin.save()
        res = self.page()
        self.assertEqual((res.data["services"][0]["provider_ids"], res.data["staff"]), ([], []))

    def test_closed_unknown_and_other_businesses(self):
        other = Vendor.objects.create(name="Other", timezone="UTC", currency="USD")
        self.create()
        self.assertEqual(self.page(other).data["services"], [])
        close_vendor(self.vendor)
        self.assertEqual(self.page().status_code, 404)
        self.assertEqual(self.page(Vendor()).status_code, 404)

    def test_bad_token_is_ignored_and_page_is_read_only(self):
        self.assertEqual(self.page(HTTP_AUTHORIZATION="Bearer expired").status_code, 200)
        url = reverse("public-vendor", args=[self.vendor.pk])
        for method in ("post", "put", "patch", "delete"):
            self.assertEqual(getattr(self.client, method)(url).status_code, 405)

    def test_does_not_query_per_service(self):
        for _ in range(3):
            self.create(provider_ids=[self.staff_member.pk, self.owner_member.pk])
            self.client.force_authenticate(None)  # its own queries are not counted
            with self.assertNumQueries(3):  # business, services, providers
                self.client.get(reverse("public-vendor", args=[self.vendor.pk]))
        self.assertEqual(Service.objects.count(), 3)
        self.assertEqual(len(self.page().data["staff"]), 2)
