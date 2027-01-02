"""Changing a password, and resetting a forgotten one with an emailed link."""

import logging
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.utils.translation import gettext as _
from rest_framework import status

from audit.services import Action, record
from common.validators import normalize_email

from .contact_change import cancel_contact_changes
from .exceptions import RegistrationError
from .login import forget_failed_logins
from .mail import send_user_mail

logger = logging.getLogger(__name__)
User = get_user_model()

RESET_EMAIL_COOLDOWN = 60  # seconds between two emails to the same person


def set_password(user, new_password: str, reset: bool = False) -> None:
    """
    Save a validated password. Every JWT and reset link issued before stops working,
    because both contain a hash of the old password (see CHECK_REVOKE_TOKEN in settings).
    """
    user.set_password(new_password)
    user.save(update_fields=["password", "updated_at"])
    forget_failed_logins(user.email)
    cancel_contact_changes(user)  # perhaps started by someone who knew the old password
    record(Action.PASSWORD_RESET if reset else Action.PASSWORD_CHANGED, actor=user)
    send_user_mail(user, _("Your password was changed"), "password_changed")
    logger.info("Password of user %s changed", user.pk)


def request_password_reset(email: str) -> dict | None:
    """
    Email a reset link.

    Returns the message with the link, which must stay secret: only for demonstrations, see
    DEMO_MESSAGES.
    """
    if not settings.FRONTEND_PASSWORD_RESET_URL:
        raise ImproperlyConfigured("Set FRONTEND_PASSWORD_RESET_URL to send password reset emails.")
    user = User.objects.filter(email=normalize_email(email), is_active=True).first()
    if user is None:
        return {"text": _("No email was sent: there is no active account with this address."), "link": None}
    # A demonstration shows a link each time
    if not cache.add(f"password-reset:{user.pk}", True, RESET_EMAIL_COOLDOWN) and not settings.DEMO_MESSAGES:
        return None
    url = settings.FRONTEND_PASSWORD_RESET_URL.format(
        uid=urlsafe_base64_encode(force_bytes(user.pk)),
        token=default_token_generator.make_token(user),
    )
    # Nobody waits for the mail server: the time of the answer would reveal that the account exists.
    subject = _("Reset your password")
    body = send_user_mail(
        user, subject, "password_reset",
        {"reset_url": url, "minutes": settings.PASSWORD_RESET_TIMEOUT // 60},
        expires_at=timezone.now() + timedelta(seconds=settings.PASSWORD_RESET_TIMEOUT), only_latest=True,
    )
    return {"text": f"{subject}\n\n{body}", "link": url}


def get_user_for_reset(uid: str, token: str):
    """The user a reset link belongs to, locked. Call inside transaction.atomic()."""
    try:
        user = User.objects.select_for_update().get(
            pk=urlsafe_base64_decode(uid).decode(), is_active=True
        )
    except (User.DoesNotExist, ValidationError, ValueError):
        user = None
    if user is None or not default_token_generator.check_token(user, token):
        raise RegistrationError(
            _("This password reset link is invalid, has expired or was already used."),
            "invalid_token", status.HTTP_404_NOT_FOUND,
        )
    return user

