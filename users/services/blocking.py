"""Blocking a person who breaks the rules. Only in the admin site."""

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils.translation import gettext as _

from common.links import page_link
from users.signals import account_blocking

from .mail import send_user_mail

User = get_user_model()

DELETED = "@deleted.invalid"  # the end of the email address of a deleted account


def block_user(user, reason: str) -> None:
    """Log them out everywhere, cancel their future bookings and close what they own."""
    with transaction.atomic():
        user = User.objects.select_for_update().get(pk=user.pk)
        if not user.is_active:
            return
        user.is_active, user.block_reason = False, reason  # also makes issued JWTs unusable
        user.save(update_fields=["is_active", "block_reason", "updated_at"])
        account_blocking.send(sender=User, user=user, reason=reason)
        _tell(user, _("We have blocked your account"))


def unblock_user(user) -> None:
    """Their businesses stay closed: each needs its own decision."""
    with transaction.atomic():
        user = User.objects.select_for_update().get(pk=user.pk)
        if user.is_active or user.email.endswith(DELETED):
            return
        user.is_active, user.block_reason = True, ""
        user.save(update_fields=["is_active", "block_reason", "updated_at"])
        _tell(user, _("Your account is open again"))


def _tell(user, subject: str) -> None:
    send_user_mail(user, subject, "account_blocked", {
        "blocked": not user.is_active, "reason": user.block_reason, "terms_url": page_link("terms"),
    })
