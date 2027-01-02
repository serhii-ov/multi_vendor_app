"""Deleting data that is no longer needed. The periods are in settings.RETENTION."""

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from audit.services import delete_old_events
from users.services import (
    delete_unused_photos, purge_contact_changes, purge_expired_registrations, purge_phone_quotas,
    unused_photos,
)
from vendors.models import StaffInvitation, TimeOff, Vendor, VendorVerification
from vendors.signals import retention_applying, vendor_erasing

ERASED_NAME = "Closed business"


def apply_retention_rules(dry_run: bool = False) -> dict[str, int]:
    """Returns how many rows each rule removed, or would remove with `dry_run`."""
    now, keep = timezone.now(), settings.RETENTION
    with transaction.atomic():
        counts = {
            "expired sign-ups": purge_expired_registrations(),
            "contact changes": purge_contact_changes(),
            "SMS counters": purge_phone_quotas(),
            "unanswered invitations": StaffInvitation.objects.filter(
                created_at__lte=now - keep["INVITATION"]
            ).delete()[0],
            "past time off": TimeOff.objects.filter(ends_at__lt=now - keep["TIME_OFF"]).delete()[0],
            "closed businesses erased": _erase_closed_vendors(now - keep["CLOSED_BUSINESS"]),
            **delete_old_events(now - keep["ACCOUNT_ACTIVITY"], now - keep["BUSINESS_HISTORY"]),
        }
        for _receiver, part in retention_applying.send(sender=Vendor):
            counts.update(part)
        transaction.set_rollback(dry_run)
    # Files cannot be rolled back, so they come last.
    counts["unused photos"] = len(unused_photos()) if dry_run else delete_unused_photos()
    return counts


def _erase_closed_vendors(before) -> int:
    """The row stays, as with deleted accounts, so other records can still point to it."""
    vendors = Vendor.objects.filter(is_active=False, closed_at__lt=before).exclude(name=ERASED_NAME)
    count = 0
    for vendor in vendors:
        vendor_erasing.send(sender=Vendor, vendor=vendor)
        vendor.memberships.all().delete()
        vendor.invitations.all().delete()
        VendorVerification.objects.filter(vendor=vendor).delete()
        vendor.name = ERASED_NAME
        vendor.block_reason = vendor.description = vendor.email = vendor.phone_number = vendor.address = ""
        vendor.save()
        count += 1
    return count
