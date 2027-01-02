"""Account deletion requested by the user."""

import logging

from django.contrib.auth import get_user_model
from django.db import transaction

from audit.services import forget_user as forget_user_in_history
from outbox.services import forget_address
from users.models import ContactChange, PendingRegistration, TwoFactor
from users.signals import account_deleting

from .avatar import delete_photo_later
from .blocking import DELETED

logger = logging.getLogger(__name__)
User = get_user_model()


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
