"""Checks and locking shared by every registration step."""

from django.contrib.auth import get_user_model
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework import status

from users.models import PendingRegistration

from .exceptions import RegistrationError

User = get_user_model()
Status = PendingRegistration.Status


def ensure_not_taken(email: str, phone_number: str) -> None:
    if User.objects.filter(email__iexact=email).exists():
        raise RegistrationError(
            _("A user with this email already exists."), "email_taken",
            status.HTTP_409_CONFLICT,
        )
    if User.objects.filter(phone_number=phone_number).exists():
        raise RegistrationError(
            _("A user with this phone number already exists."), "phone_taken",
            status.HTTP_409_CONFLICT,
        )


def ensure_usable(reg: PendingRegistration, expected: str) -> None:
    if reg.status == Status.COMPLETED:
        raise RegistrationError(
            _("This registration is already completed."), "already_completed",
            status.HTTP_409_CONFLICT,
        )
    if reg.is_expired:
        raise RegistrationError(
            _("This registration has expired. Please start again."), "registration_expired",
            status.HTTP_410_GONE,
        )
    if reg.status != expected:
        raise RegistrationError(
            _("This step is not available right now."), "invalid_step",
            status.HTTP_409_CONFLICT,
        )


def cooldown_left(sent_at, cooldown) -> int:
    if not sent_at:
        return 0
    left = (sent_at + cooldown - timezone.now()).total_seconds()
    return max(0, int(left + 0.999))


def get_locked(registration_id) -> PendingRegistration:
    """Fetch with SELECT ... FOR UPDATE. Call inside transaction.atomic()."""
    try:
        return PendingRegistration.objects.select_for_update().get(pk=registration_id)
    except PendingRegistration.DoesNotExist:
        raise RegistrationError(
            _("Registration not found."), "not_found", status.HTTP_404_NOT_FOUND
        )
