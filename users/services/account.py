"""Account deletion requested by the user."""

import logging
import re

from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models import Q

from audit.services import forget_user as forget_user_in_history
from outbox.services import forget_address
from users.models import ContactChange, PendingRegistration, TwoFactor
from users.signals import account_deleting

from .avatar import delete_photo_later
from .blocking import DELETED

logger = logging.getLogger(__name__)
User = get_user_model()

NOBODY = "Deleted user"


def delete_account(user) -> None:
    """
    Erase the user's personal data and deactivate the account. Irreversible.

    The row itself stays, so bookings and reviews keep their (now anonymous)
    author. The email and phone number become free for a new registration.
    """
    with transaction.atomic():
        user = User.objects.select_for_update().get(pk=user.pk)
        forget_address(user.email)
        account_deleting.send(sender=User, user=user)
        avatar_storage, avatar_name = user.avatar.storage, user.avatar.name

        forget_user_in_history(user)
        _forget_in_admin_log(user)
        TwoFactor.objects.filter(user=user).delete()
        ContactChange.objects.filter(user=user).delete()
        PendingRegistration.objects.filter(user=user).delete()

        user.email = f"deleted-{user.pk}{DELETED}"  # .invalid never resolves (RFC 2606)
        user.phone_number = None
        user.first_name = "Deleted"
        user.last_name = "user"
        user.avatar = None
        user.is_email_verified = False
        user.is_phone_verified = False
        user.last_login = None
        user.is_active = False  # also makes issued JWTs unusable
        user.set_unusable_password()
        user.save()
        user.groups.clear()
        user.user_permissions.clear()

        delete_photo_later(avatar_storage, avatar_name)

    logger.info("Account %s deleted by its owner", user.pk)


def _forget_in_admin_log(user) -> None:
    """The admin site names people by their email address in its own log."""
    LogEntry.objects.filter(
        content_type=ContentType.objects.get_for_model(User), object_id=str(user.pk),
    ).update(object_repr=NOBODY)
    # Whole addresses only: "ann@example.com" is also the end of "joann@example.com".
    address = re.compile(rf"(?<![\w.+-]){re.escape(user.email)}(?![\w-])", re.IGNORECASE)
    for entry in LogEntry.objects.filter(
        Q(object_repr__icontains=user.email) | Q(change_message__icontains=user.email)
    ):
        entry.object_repr = address.sub(NOBODY, entry.object_repr)
        entry.change_message = address.sub(NOBODY, entry.change_message)
        entry.save(update_fields=["object_repr", "change_message"])
