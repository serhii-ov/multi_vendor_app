"""Data exports: a whole business for its owner, and the vendors/ part of a user's export."""

from django.db import transaction
from django.utils import timezone

from audit.services import Action, record, vendor_history
from vendors.models import Vendor, VendorMember, VendorVerification
from vendors.signals import vendor_exporting

from .team import invitations_for, pending_invitations

BUSINESS = [
    "id", "name", "description", "email", "phone_number", "address", "timezone", "currency", "created_at",
]


def export_vendor(vendor: Vendor, actor) -> dict:
    """Staff emails and phone numbers are private, so only what the app shows is included."""
    with transaction.atomic():
        record(Action.VENDOR_EXPORTED, vendor=vendor, actor=actor)
        members = vendor.memberships.select_related("user")
        data = {
            "exported_at": timezone.now(),
            "business": {field: getattr(vendor, field) for field in BUSINESS},
            "company": VendorVerification.objects.filter(vendor=vendor).values(
                "legal_name", "country", "registration_number", "tax_number", "address",
                "status", "submitted_at", "reviewed_at", "review_note",
            ).first(),
            "team": [{"name": m.user.get_full_name(), **_member(m)} for m in members],
            "invitations": list(
                pending_invitations(vendor).values("email", "job_title", "created_at")
            ),
            "history": [
                {
                    "created_at": event.created_at,
                    "action": event.action,
                    "by": event.actor.get_full_name() if event.actor else None,
                    "person": event.target.get_full_name() if event.target else None,
                    "details": event.details,
                }
                for event in vendor_history(vendor)
            ],
        }
        for _receiver, part in vendor_exporting.send(sender=Vendor, vendor=vendor):
            data.update(part)
    return data


def export_user_data(user) -> dict:
    memberships = VendorMember.objects.filter(user=user).select_related("vendor")
    return {
        "businesses": [{"business": m.vendor.name, **_member(m)} for m in memberships],
        "invitations": list(invitations_for(user).values("vendor__name", "job_title", "created_at")),
    }


def _member(member: VendorMember) -> dict:
    return {
        "role": member.role,
        "job_title": member.job_title,
        "joined_at": member.created_at,
        "suspended_at": member.suspended_at,
        "working_hours": list(member.working_hours.values("weekday", "start_time", "end_time")),
        "time_off": list(member.time_off.values("starts_at", "ends_at", "reason")),
    }
