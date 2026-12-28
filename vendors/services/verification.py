"""Checking the company behind a business. Administrators decide in the admin site."""

import logging

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.translation import gettext as _

from audit.services import Action, record
from vendors.models import Vendor, VendorMember, VendorVerification

logger = logging.getLogger(__name__)
Status = VendorVerification.Status


def verification_of(vendor: Vendor) -> VendorVerification:
    return VendorVerification.objects.filter(vendor=vendor).first() or VendorVerification(
        vendor=vendor, status=Status.NOT_SUBMITTED, submitted_at=None
    )


def submit_company(vendor: Vendor, data: dict, actor) -> VendorVerification:
    """Send the details for review. New details are not verified, even if the old ones were."""
    with transaction.atomic():
        Vendor.objects.select_for_update().get(pk=vendor.pk)
        verification, _created = VendorVerification.objects.update_or_create(
            vendor=vendor,
            defaults={
                **data, "status": Status.PENDING, "submitted_at": timezone.now(),
                "reviewed_at": None, "reviewed_by": None, "review_note": "",
            },
        )
        record(Action.COMPANY_SUBMITTED, vendor=vendor, actor=actor)
        transaction.on_commit(lambda: _notify_reviewers(verification), robust=True)
    return verification


def recheck_renamed(vendor: Vendor) -> None:
    """
    The team has changed the name of the business, which customers see next to the badge.
    A verified business has to be reviewed again. A new `submitted_at` also stops a reviewer
    who still has the page with the old name open. Call inside transaction.atomic().
    """
    verification = VendorVerification.objects.select_for_update().filter(
        vendor=vendor, status__in=[Status.PENDING, Status.APPROVED]
    ).first()
    if verification is None:
        return
    was_approved = verification.status == Status.APPROVED
    verification.status = Status.PENDING
    verification.submitted_at = timezone.now()
    verification.reviewed_at = verification.reviewed_by = None
    verification.review_note = ""
    verification.save()
    vendor.verification = verification  # is_verified may have been loaded before
    if was_approved:  # else the reviewers already know
        transaction.on_commit(lambda: _notify_reviewers(verification), robust=True)


def review_company(verification: VendorVerification, approve: bool, note: str, reviewer) -> None:
    """An approval can be withdrawn later by rejecting."""
    with transaction.atomic():
        verification.status = Status.APPROVED if approve else Status.REJECTED
        verification.review_note = note
        verification.reviewed_at = timezone.now()
        verification.reviewed_by = reviewer
        verification.save()
        # Without an actor: customers see the platform, not the name of our employee.
        action = Action.COMPANY_APPROVED if approve else Action.COMPANY_REJECTED
        record(action, vendor=verification.vendor, note=note)
        transaction.on_commit(lambda: _notify_owner(verification), robust=True)
    logger.info("Company of business %s: %s", verification.vendor_id, verification.status)


def same_company(verification: VendorVerification):
    """Other businesses with this registration number: branches, or someone pretending."""
    return VendorVerification.objects.filter(
        country=verification.country, registration_number=verification.registration_number
    ).exclude(pk=verification.pk).select_related("vendor")


def _notify_reviewers(verification: VendorVerification) -> None:
    if settings.COMPANY_REVIEW_EMAIL:
        send_mail(
            subject=_("Company to verify: %(name)s") % {"name": verification.vendor.name},
            message=_("Review it in the admin site, under Vendor verifications."),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[settings.COMPANY_REVIEW_EMAIL],
        )


def _notify_owner(verification: VendorVerification) -> None:
    vendor = verification.vendor
    owner = vendor.memberships.filter(role=VendorMember.Role.OWNER).select_related("user").first()
    if owner is None:
        return
    approved = verification.status == Status.APPROVED
    subject = _("%(name)s is verified") if approved else _("%(name)s could not be verified")
    send_mail(
        subject=subject % {"name": vendor.name},
        message=render_to_string("vendors/emails/company_reviewed.txt", {
            "name": vendor.name, "company": verification.legal_name,
            "approved": approved, "note": verification.review_note,
        }),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[owner.user.email],
    )
