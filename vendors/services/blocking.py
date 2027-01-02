"""Blocking a business that breaks the rules. Only in the admin site."""

from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.translation import gettext as _

from common.links import page_link
from outbox.services import queue_email
from vendors.models import Vendor, VendorMember

from .vendor import update_vendor


def owner_of(vendor: Vendor):
    member = vendor.memberships.filter(role=VendorMember.Role.OWNER).select_related("user").first()
    return member and member.user


def block_vendor(vendor: Vendor, reason: str) -> None:
    """
    Close the business and cancel its future bookings. The team stays, in case it is opened
    again. The history shows the platform, not the name of our employee.
    """
    with transaction.atomic():
        vendor = Vendor.objects.select_for_update().get(pk=vendor.pk)
        if not vendor.is_active:
            return
        vendor.is_active = False
        vendor.blocked_at, vendor.block_reason = timezone.now(), reason
        update_vendor(vendor, {})
        _tell_owner(vendor, _("We have blocked %(name)s"))


def unblock_vendor(vendor: Vendor) -> None:
    """Also opens one that was closed in another way. It needs an owner who can log in."""
    with transaction.atomic():
        vendor = Vendor.objects.select_for_update().get(pk=vendor.pk)
        if vendor.is_active:
            return
        vendor.is_active = True
        vendor.blocked_at, vendor.block_reason = None, ""
        update_vendor(vendor, {})
        _tell_owner(vendor, _("%(name)s is open again"))


def _tell_owner(vendor: Vendor, subject: str) -> None:
    owner = owner_of(vendor)
    if owner:
        queue_email(owner.email, subject % {"name": vendor.name}, render_to_string("vendors/emails/blocked.txt", {
            "name": vendor.name, "blocked": not vendor.is_active, "reason": vendor.block_reason,
            "terms_url": page_link("terms"), "business_url": page_link(f"businesses/{vendor.pk}"),
        }))
