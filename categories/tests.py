from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.urls import reverse

from audit.models import AuditEvent
from services.models import Service
from services.tests.test_services import ServiceTestCase
from vendors.services import close_vendor

from .models import Category


class CategoryTests(ServiceTestCase):
    def setUp(self):
        super().setUp()
        Category.objects.exclude(parent=None).delete()  # those of the migration
        Category.objects.all().delete()
        self.hair = Category.objects.create(name="Hair")
        self.cut = Category.objects.create(name="Haircut", parent=self.hair)

    def test_list_is_public(self):
        Category.objects.create(name="Beard", parent=self.hair)
        Category.objects.create(name="Art")
        self.client.force_authenticate(None)
        with self.assertNumQueries(2):
            res = self.client.get(reverse("categories"))
        self.assertEqual(
            [(c["name"], [s["name"] for s in c["subcategories"]]) for c in res.data],
            [("Art", []), ("Hair", ["Beard", "Haircut"])])
        self.assertEqual(self.client.post(reverse("categories"), {"name": "X"}).status_code, 405)

    def test_only_two_levels(self):
        for category in (
            Category(name="Fringe", parent=self.cut),  # a third level
            Category(name="hair"),  # the same name
            Category(name="HAIRCUT", parent=self.hair),
        ):
            with self.subTest(category.name), self.assertRaises(ValidationError):
                category.full_clean()
        other = Category.objects.create(name="Beauty")
        for parent in (other, self.hair):  # has subcategories; itself
            self.hair.parent = parent
            with self.subTest(parent=parent.name), self.assertRaises(ValidationError):
                self.hair.full_clean()
        Category(name="Haircut", parent=other).full_clean()  # elsewhere the name is free
        with self.assertRaises(IntegrityError), transaction.atomic():
            Category.objects.create(name="hair")

    def test_category_of_a_service(self):
        res = self.create(category_id=self.cut.pk)
        self.assertEqual((res.status_code, res.data["category_id"], res.data["category"]),
                         (201, self.cut.pk, "Haircut"), res.data)
        service = res.data["id"]
        self.assertEqual(self.edit(service, name="Cut").data["category"], "Haircut")  # not sent: unchanged
        self.assertEqual(self.edit(service, category_id=self.hair.pk).data["category"], "Hair")
        self.assertEqual(AuditEvent.objects.latest("created_at").details["changes"],
                         {"category": ["Hair › Haircut", "Hair"]})
        self.assertIsNone(self.edit(service, category_id=None).data["category"])
        self.assertIsNone(self.create().data["category_id"])
        self.assertIn("category_id", self.create(category_id=service).data)  # not a category
        self.assertEqual(self.edit(service, self.staff, category_id=self.cut.pk).status_code, 403)

    def test_public_page(self):
        self.create(category_id=self.cut.pk)
        self.client.force_authenticate(None)
        page = self.client.get(reverse("public-vendor", args=[self.vendor.pk])).data
        self.assertEqual(page["services"][0]["category"], "Haircut")

    def test_used_ones_cannot_be_deleted(self):
        self.create(category_id=self.cut.pk)
        for category in (self.cut, self.hair):
            with self.assertRaises(ProtectedError):
                category.delete()
        close_vendor(self.vendor)
        Service.objects.update(category=None)
        self.cut.delete()
        self.hair.delete()

    def test_admin_site(self):
        boss = self.owner.__class__.objects.create_superuser(
            email="boss@example.com", password="Zebra-lamp-2026", first_name="B", last_name="B")
        self.client.force_authenticate(None)
        self.client.force_login(boss)
        url = reverse("admin:categories_category_add")
        self.assertEqual(self.client.post(url, {"name": "Fringe", "parent": self.cut.pk}).status_code, 200)
        self.assertEqual(self.client.post(url, {"name": "Styling", "parent": self.hair.pk}).status_code, 302)
        self.assertContains(self.client.get(reverse("admin:categories_category_changelist")), "Styling")
        self.create(self.owner, category_id=self.cut.pk)
        self.client.force_authenticate(None)
        self.client.force_login(boss)
        self.assertContains(self.client.get(reverse("admin:services_service_changelist")), "Hair › Haircut")
