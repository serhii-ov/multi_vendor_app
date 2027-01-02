"""Step 2 to 3: the confirmation link sent by email."""

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework import status

from outbox.services import queue_email
from users.models import PendingRegistration

from .config import conf
from .exceptions import RegistrationError
from .guards import cooldown_left, ensure_usable, get_locked
from .tokens import generate_email_token, hash_email_token

Status = PendingRegistration.Status


def build_confirm_url(token: str, business=None) -> str:
    """`business`: id of the one whose page the person came from, to return there afterwards."""
    if not settings.FRONTEND_CONFIRM_URL:
        raise ImproperlyConfigured("Set FRONTEND_CONFIRM_URL to send confirmation emails.")
    url = settings.FRONTEND_CONFIRM_URL.format(token=token)
    return f"{url}&business={business}" if business else url


def send_confirmation_email(reg: PendingRegistration, business=None) -> None:
    """`business`: see build_confirm_url()."""
    if reg.email_send_count >= conf("EMAIL_MAX_SENDS"):
        raise RegistrationError(
            _("Too many emails requested. Please start the registration again."),
            "too_many_emails", status.HTTP_429_TOO_MANY_REQUESTS,
        )
    wait = cooldown_left(reg.email_sent_at, conf("EMAIL_RESEND_COOLDOWN"))
    if wait:
        raise RegistrationError(
            _("Please wait %(s)d seconds before requesting a new email.") % {"s": wait},
            "resend_cooldown", status.HTTP_429_TOO_MANY_REQUESTS,
        )

    # A new token invalidates the link in any previous email.
    token = generate_email_token()
    reg.email_token_hash = hash_email_token(token)
    reg.email_sent_at = timezone.now()
    reg.email_send_count += 1
    reg.save()

    context = {
        "first_name": reg.first_name,
        "confirm_url": build_confirm_url(token, business),
        "expires_at": reg.expires_at,
    }
    subject = _("Confirm your email address")
    body = render_to_string("users/emails/confirm_email.txt", context)
    queue_email(
        reg.email, subject, body, html=render_to_string("users/emails/confirm_email.html", context),
        urgent=True, expires_at=reg.expires_at, only_latest=True,
    )
    # Not stored, see DEMO_MESSAGES
    reg.demo_message = {"text": f"{subject}\n\n{body}", "link": context["confirm_url"]}


def resend_confirmation_email(registration_id, business=None) -> PendingRegistration:
    with transaction.atomic():
        reg = get_locked(registration_id)
        ensure_usable(reg, Status.AWAITING_EMAIL)
        send_confirmation_email(reg, business)
    return reg
