"""
Emails wait in the database until the command send_emails sends them. So nobody waits for the
mail server, an email exists exactly if its booking was saved, and failures are tried again.
"""

import logging
from datetime import timedelta
from smtplib import SMTPDataError, SMTPRecipientsRefused

from django.conf import settings
from django.core.mail import EmailMessage, get_connection
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.utils import timezone

from .models import QueuedEmail

logger = logging.getLogger(__name__)

KEEP_TRYING = timedelta(days=2)
MAX_DELAY = timedelta(hours=3)  # between two attempts


def queue_email(to: str, subject: str, body: str, expires_at=None) -> None:
    """Call inside the transaction of the change. After `expires_at` the email is no longer of use."""
    now = timezone.now()
    QueuedEmail.objects.create(
        to=to, subject=subject, body=body, next_attempt_at=now, expires_at=expires_at or now + KEEP_TRYING)


def send_queued_emails() -> int:
    """
    Returns how many were sent. Raises OSError if the mail server cannot be used; the emails
    then stay in the queue. May run several times at once.
    """
    _delete_expired()
    if not _due().exists():
        return 0
    sent = 0
    connection = get_connection()
    connection.open()  # one for all of them
    try:
        while (was_sent := _send_next(connection)) is not None:
            sent += was_sent
    finally:
        connection.close()
    return sent


def _due():
    """Only the oldest one for each address, so that "cancelled" never comes before "confirmed"."""
    older = QueuedEmail.objects.filter(to=OuterRef("to"), pk__lt=OuterRef("pk"))
    return QueuedEmail.objects.filter(
        ~Exists(older), next_attempt_at__lte=timezone.now()).order_by("pk")


def _send_next(connection) -> bool | None:
    """Whether the next email was sent. None: there is none."""
    server_error = None
    with transaction.atomic():
        email = _due().select_for_update(skip_locked=True).first()
        if email is None:
            return None
        try:
            connection.send_messages([
                EmailMessage(email.subject, email.body, settings.DEFAULT_FROM_EMAIL, [email.to])])
        except OSError as exc:  # includes all errors of smtplib
            _postpone(email, exc)
            if not isinstance(exc, (SMTPRecipientsRefused, SMTPDataError)):
                server_error = exc  # not only about this email
        except Exception:
            logger.exception("Email %s about a booking cannot be sent", email.pk)
            email.delete()
        else:
            email.delete()
            return True
    if server_error:
        raise server_error
    return False


def _postpone(email: QueuedEmail, exc: Exception) -> None:
    """For 1, 2, 4... minutes."""
    email.attempts += 1
    delay = min(timedelta(minutes=2 ** min(email.attempts - 1, 10)), MAX_DELAY)
    email.next_attempt_at = timezone.now() + delay
    email.last_error = f"{type(exc).__name__}: {exc}"[:500]
    email.save(update_fields=["attempts", "next_attempt_at", "last_error"])


def _delete_expired() -> None:
    with transaction.atomic():
        expired = QueuedEmail.objects.select_for_update(skip_locked=True).filter(
            expires_at__lte=timezone.now())
        for email in expired:
            logger.error("Email %s about a booking was not delivered in time: %s", email.pk, email.last_error)
            email.delete()
