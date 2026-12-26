"""Cleanup when a user deletes their account."""

import logging

from audit.services import Action, record
from common.validators import normalize_email
from vendors.models import StaffInvitation, Vendor, VendorMember

from .vendor import close_vendor

logger = logging.getLogger(__name__)
Role = VendorMember.Role


def forget_user(user) -> None:
    """The user is deleting their account: close their businesses and leave the others."""
    for vendor in Vendor.objects.filter(memberships__user=user, memberships__role=Role.OWNER):
        close_vendor(vendor, actor=user)
        logger.info("Business %s closed: its owner deleted their account", vendor.pk)
    for member in VendorMember.objects.filter(user=user).select_related("vendor"):
        record(Action.MEMBER_LEFT, vendor=member.vendor, actor=user, target=user)
        member.delete()
    StaffInvitation.objects.filter(email=normalize_email(user.email)).delete()
