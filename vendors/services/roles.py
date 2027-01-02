"""Admins, suspended members and handing the business over to someone else."""

import logging

from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework import status

from audit.services import Action, record
from common.links import page_link
from outbox.services import queue_email
from vendors.models import Vendor, VendorMember
from vendors.signals import member_leaving

from .exceptions import VendorError
from .vendor import refuse_if_owner_of_blocked
from .work_time import notify_member_with_conflict

logger = logging.getLogger(__name__)
Role = VendorMember.Role


def lock_member(member: VendorMember) -> VendorMember:
    """The current state of `member`, locked. Call inside transaction.atomic()."""
    locked = (
        VendorMember.objects.select_for_update(of=("self",))
        .select_related("vendor", "user").filter(pk=member.pk).first()
    )
    if locked is None:
        raise VendorError(
            _("This person is no longer in the team."), "not_found", status.HTTP_404_NOT_FOUND
        )
    return locked


def _lock_not_owner(member: VendorMember) -> VendorMember:
    member = lock_member(member)
    if member.is_owner:
        raise VendorError(
            _("This cannot be done to the owner. Transfer the ownership first."),
            "is_owner", status.HTTP_409_CONFLICT,
        )
    return member


def change_role(member: VendorMember, role: str, actor=None) -> VendorMember:
    """Between admin and staff. For the owner see transfer_ownership()."""
    if role not in (Role.ADMIN, Role.STAFF):
        raise ValueError(role)
    with transaction.atomic():
        member = _lock_not_owner(member)
        if role != member.role:
            record(
                Action.ROLE_CHANGED, vendor=member.vendor, actor=actor, target=member.user,
                old=member.role, new=role,
            )
        member.role = role
        member.save(update_fields=["role"])
    logger.info("Member %s is now %s", member.pk, role)
    return member


def suspend_member(member: VendorMember, actor=None) -> VendorMember:
    """Block access to the business, but keep the role, working hours and time off."""
    with transaction.atomic():
        member = _lock_not_owner(member)
        if not member.is_suspended:
            member_leaving.send(sender=VendorMember, member=member)
            record(Action.MEMBER_SUSPENDED, vendor=member.vendor, actor=actor, target=member.user)
            member.suspended_at = timezone.now()
            member.save(update_fields=["suspended_at"])
    logger.info("Member %s suspended", member.pk)
    return member


def restore_member(member: VendorMember, actor=None) -> VendorMember:
    """
    End a suspension. The hours apply again, and may now overlap with hours the person
    has set elsewhere in the meantime.
    """
    with transaction.atomic():
        member = lock_member(member)
        if member.is_suspended:
            record(Action.MEMBER_RESTORED, vendor=member.vendor, actor=actor, target=member.user)
            member.suspended_at = None
            member.save(update_fields=["suspended_at"])
            transaction.on_commit(
                lambda: notify_member_with_conflict(member, "restored"), robust=True
            )
    logger.info("Member %s restored", member.pk)
    return member


def transfer_ownership(owner: VendorMember, new_owner: VendorMember) -> VendorMember:
    """Make another member the owner. The old owner stays as an admin and is returned."""
    with transaction.atomic():
        Vendor.objects.select_for_update().get(pk=owner.vendor_id)  # one transfer at a time
        owner, new_owner = lock_member(owner), lock_member(new_owner)
        if not owner.is_owner or new_owner.vendor_id != owner.vendor_id:
            raise VendorError(
                _("Only the owner of the business can do this."), "not_owner",
                status.HTTP_403_FORBIDDEN,
            )
        if new_owner.pk == owner.pk:
            raise VendorError(
                _("This person already owns the business."), "is_owner", status.HTTP_409_CONFLICT
            )
        if new_owner.is_suspended or not new_owner.user.is_active:
            raise VendorError(
                _("A suspended member cannot become the owner."), "suspended",
                status.HTTP_409_CONFLICT,
            )
        if not new_owner.user.is_fully_verified:  # as in create_vendor()
            raise VendorError(
                _("The new owner must have a verified email and phone number."),
                "not_verified", status.HTTP_409_CONFLICT,
            )
        refuse_if_owner_of_blocked(new_owner.user)
        # In this order: a business can never have two owners.
        owner.role = Role.ADMIN
        owner.save(update_fields=["role"])
        new_owner.role = Role.OWNER
        new_owner.save(update_fields=["role"])
        record(
            Action.OWNERSHIP_TRANSFERRED, vendor=owner.vendor, actor=owner.user,
            target=new_owner.user,
        )
        for member in (owner, new_owner):
            _send_transfer_email(member.user.email, owner, new_owner)
    logger.info("Business %s transferred: %s -> %s", owner.vendor_id, owner.pk, new_owner.pk)
    return owner


def _send_transfer_email(to: str, old_owner: VendorMember, new_owner: VendorMember) -> None:
    queue_email(
        to,
        _("%(name)s has a new owner") % {"name": old_owner.vendor.name},
        render_to_string("vendors/emails/ownership_transferred.txt", {
            "name": old_owner.vendor.name,
            "old_owner": old_owner.user.get_full_name(),
            "new_owner": new_owner.user.get_full_name(),
            "business_url": page_link(f"businesses/{old_owner.vendor_id}"),
        }),
    )
