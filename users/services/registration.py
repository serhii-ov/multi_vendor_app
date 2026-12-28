"""Starting a registration and turning a confirmed one into a user."""

import logging

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework import status

from users.models import PendingRegistration

from .config import conf
from .exceptions import RegistrationError
from .guards import ensure_not_taken, ensure_usable
from .phone_verification import send_phone_code
from .tokens import hash_email_token

logger = logging.getLogger(__name__)
User = get_user_model()
Status = PendingRegistration.Status


def start_registration(data: dict) -> PendingRegistration:
    """Step 1. `data` is validated serializer data with a hashed password."""
    ensure_not_taken(data["email"], data["phone_number"])
    with transaction.atomic():
        reg = PendingRegistration.objects.create(
            **data,
            terms_version=settings.TERMS_VERSION,
            expires_at=timezone.now() + conf("REGISTRATION_TTL"),
        )
        send_phone_code(reg)
    return reg


def confirm_email(token: str, password: str):
    """
    Step 3. Creates the user and returns it.

    The link proves who owns the email, the password who signed up. Both must be the same
    person: otherwise someone could sign up with another person's email, wait for them to
    click the link, and share the account.
    """
    token_hash = hash_email_token(token or "")
    with transaction.atomic():
        reg = (
            PendingRegistration.objects.select_for_update()
            .filter(email_token_hash=token_hash)
            .exclude(email_token_hash="")
            .first()
        )
        if reg is None:
            raise RegistrationError(
                _("This confirmation link is invalid or has been replaced by a newer one."),
                "invalid_token", status.HTTP_404_NOT_FOUND,
            )
        ensure_usable(reg, Status.AWAITING_EMAIL)
        if not check_password(password, reg.password):
            raise RegistrationError(
                _("Wrong password. Enter the one you chose when signing up."), "wrong_password"
            )
        ensure_not_taken(reg.email, reg.phone_number)

        user = _create_user(reg)

        reg.email_verified_at = user.terms_accepted_at
        reg.status = Status.COMPLETED
        reg.erase_personal_data()
        reg.user = user
        reg.save()

        # Other unfinished sign-ups for the same email/phone are now dead ends.
        PendingRegistration.objects.filter(
            Q(email__iexact=user.email) | Q(phone_number=user.phone_number)
        ).exclude(status=Status.COMPLETED).delete()

    logger.info("Registration completed for user %s", user.pk)
    return user


def _create_user(reg: PendingRegistration):
    user = User(
        email=reg.email,
        phone_number=reg.phone_number,
        first_name=reg.first_name,
        last_name=reg.last_name,
        password=reg.password,  # already hashed in step 1
        language=reg.language,
        timezone=reg.timezone,
        is_phone_verified=True,
        is_email_verified=True,
        terms_accepted_at=timezone.now(),
        terms_version=reg.terms_version,
    )
    try:
        with transaction.atomic():
            user.save()
    except IntegrityError:
        # Someone registered the same email/phone between the check and the insert.
        raise RegistrationError(
            _("A user with this email or phone number already exists."),
            "already_registered", status.HTTP_409_CONFLICT,
        )
    return user
