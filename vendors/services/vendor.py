"""Creating, editing and closing a business."""

from django.db import transaction
from django.utils.translation import gettext as _
from rest_framework import status

from audit.services import Action, record
from vendors.models import Vendor, VendorMember, VendorVerification
from vendors.signals import currency_changing, timezone_changing, vendor_closing
from .exceptions import VendorError
from .verification import recheck_renamed
from .work_time import notify_members_with_conflicts

Role = VendorMember.Role


def create_vendor(user, data: dict) -> VendorMember:
    """Create a business and make `user` its owner. Returns the owner's membership."""
    if not user.is_fully_verified:
        raise VendorError(
            _("Verify your email and phone number before creating a business."),
            "not_verified", status.HTTP_403_FORBIDDEN,
        )
    with transaction.atomic():
        refuse_if_owner_of_blocked(user)
        vendor = Vendor.objects.create(**data)
        record(Action.VENDOR_CREATED, vendor=vendor, actor=user)
        return VendorMember.objects.create(vendor=vendor, user=user, role=Role.OWNER)


def refuse_if_owner_of_blocked(user) -> None:
    """Whoever owns a business that we have blocked gets no other one."""
    if Vendor.objects.filter(
        blocked_at__isnull=False, memberships__user=user, memberships__role=Role.OWNER,
    ).exists():
        raise VendorError(
            _("We have blocked a business of this person, so they cannot own another one."),
            "owner_blocked", status.HTTP_403_FORBIDDEN,
        )


def _changes(old: Vendor, new: Vendor) -> dict:
    """{field: [old, new]}, without the values of long or personal fields."""
    changes = {}
    for field in ("name", "description", "email", "phone_number", "address", "timezone", "currency"):
        before, after = getattr(old, field), getattr(new, field)
        if before != after:
            show = field in ("name", "timezone", "currency")
            changes[field] = [before, after] if show else None
    return changes


def update_vendor(vendor: Vendor, data: dict, actor=None) -> None:
    """
    Save `data` on the business. Reopening it brings everyone's working hours back,
    and a new time zone moves them, so either can cause overlaps with other businesses.
    """
    with transaction.atomic():
        old = Vendor.objects.select_for_update().get(pk=vendor.pk)
        if data:
            if not old.is_active:
                raise VendorError(
                    _("This business is closed."), "closed", status.HTTP_409_CONFLICT
                )
            # `vendor` was loaded before the lock: do not write back old values.
            for field in Vendor._meta.concrete_fields:
                setattr(vendor, field.attname, getattr(old, field.attname))
        for field, value in data.items():
            setattr(vendor, field, value)
        vendor.save()
        if "name" in data and vendor.name != old.name:  # not for administrators: they pass no data
            recheck_renamed(vendor)
        if vendor.timezone != old.timezone:
            timezone_changing.send(sender=Vendor, vendor=old, timezone=vendor.timezone)
        if "currency" in data and vendor.currency != old.currency:
            currency_changing.send(sender=Vendor, vendor=vendor)
        changes = _changes(old, vendor)
        if changes:
            record(Action.VENDOR_UPDATED, vendor=vendor, actor=actor, changes=changes)
        if vendor.is_active != old.is_active:
            record(
                Action.VENDOR_REOPENED if vendor.is_active else Action.VENDOR_CLOSED,
                vendor=vendor, actor=actor,
            )
            if not vendor.is_active:
                vendor_closing.send(sender=Vendor, vendor=vendor, actor=actor)
        reopened = vendor.is_active and not old.is_active
        if reopened or vendor.timezone != old.timezone:
            # After the commit; a mail failure is only logged.
            transaction.on_commit(
                lambda: notify_members_with_conflicts(
                    vendor, "reopened" if reopened else "timezone"
                ),
                robust=True,
            )


@transaction.atomic
def close_vendor(vendor: Vendor, actor=None) -> None:
    """Deactivate a business, and drop its team, contact and company details."""
    record(Action.VENDOR_CLOSED, vendor=vendor, actor=actor)
    vendor.is_active = False
    vendor.email = ""
    vendor.phone_number = ""
    vendor.address = ""
    vendor.save()
    vendor_closing.send(sender=Vendor, vendor=vendor, actor=actor)
    VendorVerification.objects.filter(vendor=vendor).delete()
    vendor.invitations.all().delete()
    vendor.memberships.all().delete()
