from datetime import time

from django.urls import reverse
from django.utils import timezone

from categories.models import Category
from services.models import Service
from vendors.models import Vendor, VendorMember, WorkingHours
from vendors.services import close_vendor

from .test_services import ServiceTestCase


class CatalogTests(ServiceTestCase):
    def setUp(self):
        super().setUp()
        self.hair = Category.objects.get(name="Hair")
        self.cut = Category.objects.get(name="Haircut")
        self.nails = Category.objects.get(name="Nails")
        WorkingHours.objects.create(
            member=self.staff_member, weekday=0, start_time=time(9), end_time=time(17))

    def add(self, name="Haircut", category=None, **data):
        data = {"provider_ids": [self.staff_member.pk], **data}
        res = self.create(name=name, category_id=category and category.pk, **data)
        self.assertEqual(res.status_code, 201, res.data)
        return res.data["id"]

    def get(self, url="catalog", **query):
        self.client.force_authenticate(None)
        return self.client.get(reverse(url), query)

    def names(self, **query):
        return [service["name"] for service in self.get(**query).data["results"]]

    def test_exactly_the_public_fields(self):
        self.add(category=self.cut)
        [service] = self.get().data["results"]
        self.assertEqual(set(service), {"id", "name", "category", "duration_minutes", "price", "vendor"})
        self.assertEqual(set(service["vendor"]), {"id", "name", "address", "currency", "is_verified"})
        self.assertEqual(service["category"], "Haircut")

    def test_by_category(self):
        self.add("Wash", self.hair)
        self.add("Cut", self.cut)
        self.add("Gel", self.nails)
        self.add("Gift card")
        self.assertEqual(self.names(), ["Cut", "Gel", "Gift card", "Wash"])
        self.assertEqual(self.names(category=self.hair.pk), ["Cut", "Wash"])
        self.assertEqual(self.names(category=self.cut.pk), ["Cut"])
        for unknown in (self.owner_member.pk, "x"):
            self.assertEqual(self.get(category=unknown).status_code, 404)
        self.assertEqual(
            [(c["name"], c["service_count"], [(s["name"], s["service_count"]) for s in c["subcategories"]])
             for c in self.get("catalog-categories").data],
            [("Hair", 2, [("Haircut", 1)]), ("Nails", 1, [])])

    def test_only_what_can_be_booked(self):
        self.add(category=self.cut)
        self.add("Hidden", self.cut, is_hidden=True)
        self.add("Nobody", self.cut, provider_ids=[])
        self.add("No hours", self.cut, provider_ids=[self.owner_member.pk])
        self.assertEqual(self.names(), ["Haircut"])
        self.assertEqual(self.get("catalog-categories").data[0]["service_count"], 1)

        member = VendorMember.objects.filter(pk=self.staff_member.pk)
        member.update(suspended_at=timezone.now())
        self.assertEqual(self.names(), [])
        member.update(suspended_at=None)
        self.assertEqual(self.names(), ["Haircut"])
        close_vendor(self.vendor)
        self.assertEqual(self.names(), [])
        self.assertEqual(self.get("catalog-categories").data, [])

    def test_pages_without_a_query_per_service(self):
        vendor = Vendor.objects.get(pk=self.vendor.pk)
        services = Service.objects.bulk_create(
            Service(vendor=vendor, name=f"S{n:02}", duration_minutes=30, price=1, category=self.cut) for n in range(25))
        self.staff_member.services.set(services)
        self.client.force_authenticate(None)  # its own queries are not counted
        with self.assertNumQueries(2):  # how many, and the page
            first = self.client.get(reverse("catalog")).data
        self.assertEqual((first["count"], len(first["results"])), (25, 20))
        self.assertEqual(len(self.names(page=2)), 5)
        with self.assertNumQueries(3):  # counts, main categories, subcategories
            self.client.get(reverse("catalog-categories"))

    def test_booking_needs_a_login(self):
        service = self.add()
        self.client.force_authenticate(None)
        res = self.client.post(reverse("my-bookings"), {"service_id": service}, format="json")
        self.assertEqual(res.status_code, 401)
        self.assertEqual(self.client.post(reverse("catalog")).status_code, 405)
