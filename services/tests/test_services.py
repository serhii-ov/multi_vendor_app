from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from audit.models import AuditEvent
from services.models import Service
from services.services import update_service
from users.services import export_account
from vendors.models import Vendor, VendorMember
from vendors.services import apply_retention_rules, close_vendor
from vendors.tests.test_roles import RoleTestCase

HAIRCUT = {"name": "Haircut", "duration_minutes": 45, "price": "500.00"}


class ServiceTestCase(RoleTestCase):
    def api(self, user, method, *args, data=None, vendor=None):
        self.client.force_authenticate(user)
        url = reverse(f"services:{'detail' if args else 'list'}", args=[(vendor or self.vendor).pk, *args])
        return getattr(self.client, method)(url, data, format="json")

    def create(self, user=None, **data):
        return self.api(user or self.owner, "post", data={**HAIRCUT, **data})

    def edit(self, service_id, user=None, **data):
        return self.api(user or self.owner, "patch", service_id, data=data)


class ServiceTests(ServiceTestCase):
    def test_create_edit_and_list(self):
        res = self.create(name=" Hair\n cut ", provider_ids=[self.staff_member.pk])
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual((res.data["name"], res.data["price"], res.data["is_hidden"]),
                         ("Hair cut", "500.00", False))
        res = self.edit(res.data["id"], price="0", duration_minutes=60)
        self.assertEqual((res.status_code, res.data["price"], res.data["duration_minutes"]),
                         (200, "0.00", 60), res.data)
        listed = self.api(self.staff, "get").data
        self.assertEqual([s["name"] for s in listed], ["Hair cut"])
        self.assertEqual(listed[0]["provider_ids"], [str(self.staff_member.pk)])

    def test_invalid_input(self):
        for field, values in {
            "name": ["", "evil.com", "x" * 151],
            "duration_minutes": [0, 4, 1441, -5, "x"],
            "break_minutes": [-1, 241, "x"],
            "price": ["-1", "1.234", "x", "123456789.00"],
            "provider_ids": [["x"], "x"],
        }.items():
            for value in values:
                with self.subTest(field=field, value=value):
                    res = self.create(**{field: value})
                    self.assertEqual((res.status_code, list(res.data)), (400, [field]))
        res = self.api(self.owner, "post", data={})
        self.assertEqual(set(res.data), {"name", "duration_minutes", "price"})
        self.assertFalse(Service.objects.exists())

    def test_database_rejects_impossible_values(self):
        for values in ({"duration_minutes": 0, "price": 1}, {"duration_minutes": 30, "price": -1},
                       {"duration_minutes": 30, "price": 1, "break_minutes": 241}):
            with self.assertRaises(IntegrityError), transaction.atomic():
                Service.objects.create(vendor=self.vendor, name="X", **values)

    def test_access(self):
        service = self.create().data["id"]
        for user, read, write in [
            (self.owner, 200, 200), (self.admin, 200, 200), (self.staff, 200, 403),
            (self.stranger, 404, 404), (None, 401, 401),
        ]:
            with self.subTest(user=user):
                self.assertEqual(self.api(user, "get").status_code, read)
                self.assertEqual(self.api(user, "get", service).status_code, read)
                self.assertEqual(self.api(user, "patch", service, data={"name": "New"}).status_code, write)
                created = self.api(user, "post", data=HAIRCUT).status_code
                self.assertEqual(created, 201 if write == 200 else write)

    def test_services_cannot_be_deleted(self):
        service = self.create().data["id"]
        self.assertEqual(self.api(self.owner, "delete", service).status_code, 405)

    def test_businesses_are_separate(self):
        other = Vendor.objects.create(name="Other", timezone="UTC", currency="USD")
        VendorMember.objects.create(vendor=other, user=self.stranger, role="owner")
        service = self.create().data["id"]
        self.assertEqual(self.api(self.stranger, "get", vendor=other).data, [])
        for method in ("get", "patch"):
            res = self.api(self.stranger, method, service, data={}, vendor=other)
            self.assertEqual(res.status_code, 404)

    def test_hide_and_show(self):
        service = self.create().data["id"]
        for hidden in (True, False):
            self.assertEqual(self.edit(service, is_hidden=hidden).data["is_hidden"], hidden)
            self.assertEqual(len(self.api(self.staff, "get").data), 1)

    def test_closed_business(self):
        service = self.create().data["id"]
        close_vendor(self.vendor)
        self.assertEqual(self.api(self.owner, "get", service).status_code, 404)


class ProviderTests(ServiceTestCase):
    def test_only_members_of_the_business(self):
        other = VendorMember.objects.create(
            vendor=Vendor.objects.create(name="Other", timezone="UTC", currency="USD"), user=self.stranger)
        res = self.create(provider_ids=[self.staff_member.pk, other.pk])
        self.assertEqual((res.status_code, res.data["code"]), (409, "not_a_member"))
        self.assertFalse(Service.objects.exists())

        service = self.create(provider_ids=[self.staff_member.pk]).data["id"]
        self.assertEqual(self.edit(service, name="New", provider_ids=[other.pk]).status_code, 409)
        unchanged = self.api(self.owner, "get", service).data
        self.assertEqual((unchanged["name"], unchanged["provider_ids"]),
                         ("Haircut", [str(self.staff_member.pk)]))

    def test_replace_and_keep(self):
        both = [self.staff_member.pk, self.owner_member.pk]
        service = self.create(provider_ids=[*both, *both]).data["id"]
        self.assertCountEqual(self.edit(service, name="New").data["provider_ids"], map(str, both))
        self.assertEqual(self.edit(service, provider_ids=[]).data["provider_ids"], [])

    def test_member_who_leaves_is_removed(self):
        service = self.create(provider_ids=[self.staff_member.pk]).data["id"]
        self.member_call(self.staff, "delete", "member", self.staff_member)
        self.assertEqual(self.api(self.owner, "get", service).data["provider_ids"], [])

    def test_suspension_is_confidential_and_keeps_the_service(self):
        service = self.create(provider_ids=[self.admin_member.pk]).data["id"]
        self.member_call(self.owner, "post", "member-suspend", self.admin_member)
        self.assertEqual(self.api(self.owner, "get", service).data["provider_ids"], [str(self.admin_member.pk)])
        self.assertEqual(self.api(self.staff, "get", service).data["provider_ids"], [])
        self.assertEqual(self.api(self.staff, "get").data[0]["provider_ids"], [])

    def test_who_has_no_working_hours(self):
        everyone = [self.staff_member, self.admin_member, self.owner_member]
        res = self.create(provider_ids=[m.pk for m in everyone])
        ids = lambda *members: [str(m.pk) for m in members]
        seen = lambda user: [str(pk) for pk in self.api(user, "get").data[0]["providers_without_hours"]]
        self.assertCountEqual(map(str, res.data["providers_without_hours"]), ids(*everyone))
        self.assertEqual(seen(self.staff), ids(self.staff_member))  # not about colleagues

        self.owner_member.working_hours.create(weekday=0, start_time="09:00", end_time="12:00")
        self.assertCountEqual(seen(self.owner), ids(self.staff_member, self.admin_member))
        self.member_call(self.owner, "post", "member-suspend", self.admin_member)
        self.assertEqual(seen(self.owner), ids(self.staff_member))
        self.staff_member.working_hours.create(weekday=0, start_time="09:00", end_time="12:00")
        self.assertEqual((seen(self.owner), seen(self.staff)), ([], []))

    def test_list_does_not_query_per_service(self):
        def queries():
            with self.assertNumQueries(3):  # membership, services, providers
                self.api(self.owner, "get")

        for _ in range(3):
            self.create(provider_ids=[self.staff_member.pk, self.owner_member.pk])
            queries()


class RecordTests(ServiceTestCase):
    def test_history(self):
        service = self.create().data["id"]
        self.edit(service, self.admin, price="600", description="Text", name="Cut",
                  provider_ids=[self.staff_member.pk])
        self.edit(service, price="600.00", name="Cut", provider_ids=[self.staff_member.pk])  # no change
        self.edit(service, is_hidden=True)
        self.edit(service, is_hidden=True)  # no change
        self.edit(service, is_hidden=False)
        events = self.call(self.owner, "get", "history", self.vendor.pk).data["results"][::-1]
        self.assertEqual([e["action"] for e in events],
                         ["service.created", "service.updated", "service.hidden", "service.shown"])
        self.assertEqual(events[1]["actor_name"], "Admin Doe")
        self.assertEqual(events[1]["details"], {"name": "Cut", "changes": {
            "name": ["Haircut", "Cut"], "description": None, "price": ["500.00", "600.00"],
            "providers": None,
        }})

    def test_edit_does_not_undo_other_changes(self):
        stale = Service.objects.get(pk=self.create().data["id"])
        update_service(stale, {"price": Decimal("700.00")})
        update_service(stale, {"name": "New"})
        stale.refresh_from_db()
        self.assertEqual((stale.name, stale.price), ("New", Decimal("700.00")))

    def test_exports(self):
        self.create(provider_ids=[self.staff_member.pk])
        res = self.call(self.owner, "post", "export", self.vendor.pk)
        self.assertEqual([(s["name"], s["providers"]) for s in res.data["services"]],
                         [("Haircut", ["Staff Doe"])])
        self.assertNotIn(self.staff.email, res.content.decode())
        self.assertEqual(export_account(self.staff)["services"],
                         [{"vendor__name": "Salon", "name": "Haircut"}])
        self.assertEqual(export_account(self.stranger)["services"], [])

    def test_erased_with_a_closed_business(self):
        self.create()
        close_vendor(self.vendor)
        apply_retention_rules()
        self.assertEqual(Service.objects.count(), 1)  # it can still be reopened
        Vendor.objects.update(closed_at=timezone.now() - timedelta(days=366))
        apply_retention_rules()
        self.assertFalse(Service.objects.exists())
        self.assertTrue(AuditEvent.objects.filter(action="service.created").exists())


class CurrencyTests(ServiceTestCase):
    def change(self, currency, **data):
        return self.call(self.owner, "patch", "detail", self.vendor.pk, data={"currency": currency, **data})

    def test_currency_without_cents(self):
        Vendor.objects.filter(pk=self.vendor.pk).update(currency="JPY")
        res = self.create(price="1500.50")
        self.assertEqual((res.status_code, list(res.data)), (400, ["price"]))
        res = self.create(price="1500.00")
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(self.edit(res.data["id"], price="0.01").status_code, 400)

    def test_change_to_a_currency_without_cents(self):
        pk = self.create(name="Trim", price="9.50", is_hidden=True).data["id"]
        res = self.change("JPY", name="New")
        self.assertEqual((res.status_code, res.data["code"]), (409, "prices_with_cents"))
        self.assertIn("Trim", res.data["detail"])
        self.vendor.refresh_from_db()
        self.assertEqual((self.vendor.currency, self.vendor.name), ("UAH", "Salon"))
        self.assertEqual(self.change("EUR").status_code, 200)
        self.edit(pk, price="9")
        self.assertEqual(self.change("JPY").status_code, 200)

    def test_only_real_currencies(self):
        for code in ("ABC", "XXX", "XAU", "DEM"):
            self.assertEqual(list(self.change(code).data), ["currency"], code)
        Vendor.objects.filter(pk=self.vendor.pk).update(currency="BGN")  # gone out of use since
        self.assertEqual(self.change("BGN", name="New").status_code, 200)
