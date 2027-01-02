"""Inviting staff, answering invitations and leaving a team."""

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework import status

from audit.services import Action, record
from common.validators import normalize_email
from vendors.models import StaffInvitation, Vendor, VendorMember
from vendors.signals import member_leaving

from .exceptions import VendorError
from .roles import lock_member

Role = VendorMember.Role


def _still_valid():
    """Old invitations stop working even before apply_retention_rules deletes them."""
    return StaffInvitation.objects.filter(
        created_at__gt=timezone.now() - settings.RETENTION["INVITATION"]
    )


def pending_invitations(vendor: Vendor):
    return _still_valid().filter(vendor=vendor)


def invite_staff(vendor: Vendor, email: str, job_title: str = "", actor=None) -> StaffInvitation:
    email = normalize_email(email)
    if vendor.memberships.filter(user__email__iexact=email).exists():
        raise VendorError(
            _("This person is already in your team."), "already_member", status.HTTP_409_CONFLICT
        )
    with transaction.atomic():
        vendor.invitations.exclude(pk__in=pending_invitations(vendor)).delete()
        # get_or_create also survives two identical requests at the same time.
        invitation, created = StaffInvitation.objects.get_or_create(
            vendor=vendor, email=email, defaults={"job_title": job_title}
        )
        if not created:
            raise VendorError(
                _("This person has already been invited."), "already_invited",
                status.HTTP_409_CONFLICT,
            )
        record(Action.INVITATION_SENT, vendor=vendor, actor=actor, email=email)
        # The invitation is also visible in the app, so a mail failure is only logged.
        transaction.on_commit(lambda: _send_invitation_email(invitation), robust=True)
    return invitation


def _send_invitation_email(invitation: StaffInvitation) -> None:
    send_mail(
        subject=_("%(name)s invites you to join their team") % {"name": invitation.vendor.name},
        message=render_to_string("vendors/emails/staff_invitation.txt", {
            "invitation": invitation, "days": settings.RETENTION["INVITATION"].days,
        }),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[invitation.email],
    )


def cancel_invitation(invitation: StaffInvitation, actor=None) -> None:
    with transaction.atomic():
        record(
            Action.INVITATION_CANCELLED, vendor=invitation.vendor, actor=actor,
            email=invitation.email,
        )
        invitation.delete()


def invitations_for(user):
    """Only a confirmed email proves that an invitation is meant for this user."""
    if not user.is_email_verified:
        return StaffInvitation.objects.none()
    return _still_valid().filter(
        email=normalize_email(user.email), vendor__is_active=True
    ).select_related("vendor")


def _get_own_invitation(user, invitation_id) -> StaffInvitation:
    invitation = invitations_for(user).select_for_update().filter(pk=invitation_id).first()
    if invitation is None:
        raise VendorError(_("Invitation not found."), "not_found", status.HTTP_404_NOT_FOUND)
    return invitation


def accept_invitation(user, invitation_id) -> VendorMember:
    with transaction.atomic():
        invitation = _get_own_invitation(user, invitation_id)
        member, _created = VendorMember.objects.get_or_create(
            vendor=invitation.vendor, user=user,
            defaults={"role": Role.STAFF, "job_title": invitation.job_title},
        )
        record(Action.INVITATION_ACCEPTED, vendor=invitation.vendor, actor=user)
        invitation.delete()
    return member


def decline_invitation(user, invitation_id) -> None:
    with transaction.atomic():
        invitation = _get_own_invitation(user, invitation_id)
        # Without a name: this person never joined the business.
        record(Action.INVITATION_DECLINED, vendor=invitation.vendor, email=invitation.email)
        invitation.delete()


def change_job_title(member: VendorMember, job_title: str, actor=None) -> VendorMember:
    with transaction.atomic():
        member = lock_member(member)
        if job_title != member.job_title:
            record(
                Action.TITLE_CHANGED, vendor=member.vendor, actor=actor, target=member.user,
                old=member.job_title, new=job_title,
            )
            member.job_title = job_title
            member.save(update_fields=["job_title"])
    return member


def remove_member(member: VendorMember, actor=None) -> None:
    """`actor` is the member when they leave."""
    with transaction.atomic():
        member = lock_member(member)
        if member.is_owner:
            raise VendorError(
                _("The owner cannot leave the business. Transfer the ownership first."),
                "owner_cannot_leave", status.HTTP_409_CONFLICT,
            )
        member_leaving.send(sender=VendorMember, member=member)
        left = actor is not None and actor.pk == member.user_id
        record(
            Action.MEMBER_LEFT if left else Action.MEMBER_REMOVED,
            vendor=member.vendor, actor=actor, target=member.user,
        )
        member.delete()
