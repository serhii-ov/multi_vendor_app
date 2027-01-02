"""Creating, editing and listing services. Access is checked in the views."""

from django.db import transaction
from django.db.models import Prefetch
from django.utils.translation import gettext as _
from rest_framework import status

from audit.services import Action, record
from vendors.models import Vendor, VendorMember
from vendors.services import VendorError

from .models import Service

EDITABLE = ("name", "description", "duration_minutes", "break_minutes", "price")


def services_for(member: VendorMember)-> list[Service] | None:
    """All services of the business, also hidden ones, as `member` may see them."""
    providers = VendorMember.objects.all()
    if not member.is_manager:
        providers = providers.filter(suspended_at=None)  # a suspension is confidential
    return Service.objects.filter(vendor=member.vendor_id).prefetch_related(
        Prefetch("providers", queryset=providers)
    )


def create_service(vendor: Vendor, data: dict, actor=None) -> Service:
    data = dict(data)
    provider_ids = data.pop("provider_ids", [])
    with transaction.atomic():
        service = Service.objects.create(vendor=vendor, **data)
        service.providers.set(_lock_team_members(vendor, provider_ids))
        record(Action.SERVICE_CREATED, vendor=vendor, actor=actor, name=service.name)
    return service


def update_service(service: Service, data: dict, actor=None) -> Service:
    """Change only the fields in `data`. Returns the saved service."""
    with transaction.atomic():
        # Loaded again: `service` may be older than another person's changes.
        service = Service.objects.select_for_update().get(pk=service.pk)
        changes = {}
        for field in EDITABLE:
            if field in data and data[field] != (old := getattr(service, field)):
                # Without the values of the description, as for a business
                changes[field] = None if field == "description" else [str(old), str(data[field])]
                setattr(service, field, data[field])
        if "provider_ids" in data:
            members = _lock_team_members(service.vendor, data["provider_ids"])
            if {member.pk for member in members} != set(service.provider_ids):
                changes["providers"] = None
                service.providers.set(members)
        was_hidden = service.is_hidden
        service.is_hidden = data.get("is_hidden", was_hidden)
        service.save()

        event = {"vendor": service.vendor, "actor": actor, "name": service.name}
        if changes:
            record(Action.SERVICE_UPDATED, **event, changes=changes)
        if service.is_hidden != was_hidden:
            record(Action.SERVICE_HIDDEN if service.is_hidden else Action.SERVICE_SHOWN, **event)
    return service


def _lock_team_members(vendor: Vendor, member_ids) -> list[VendorMember]:
    """Locked, so that nobody leaves the team before the service is saved."""
    member_ids = set(member_ids)
    members = list(vendor.memberships.select_for_update().filter(pk__in=member_ids))
    if len(members) != len(member_ids):
        raise VendorError(
            _("Some of the chosen people are no longer in the team. Reload the page."),
            "not_a_member", status.HTTP_409_CONFLICT,
        )
    return members


def export_services(vendor: Vendor) -> list[dict]:
    return [
        {
            "name": service.name,
            "description": service.description,
            "duration_minutes": service.duration_minutes,
            "break_minutes": service.break_minutes,
            "price": service.price,
            "is_hidden": service.is_hidden,
            "created_at": service.created_at,
            "providers": [member.user.get_full_name() for member in service.providers.all()],
        }
        for service in vendor.services.prefetch_related("providers__user")
    ]


def export_user_services(user) -> list[dict]:
    return list(
        Service.objects.filter(providers__user=user).values("vendor__name", "name")
    )
