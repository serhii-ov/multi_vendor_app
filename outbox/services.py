"""
Emails wait in the database until the command send_emails sends them. So nobody waits for the
mail server, an email exists exactly if the change it is about was saved, and failures are
tried again.
"""

import logging
from datetime import timedelta
from smtplib import SMTPDataError, SMTPRecipientsRefused

from django.conf import settings
from django.core.mail import EmailMultiAlternatives, get_connection
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.utils import timezone

from .models import QueuedEmail

logger = logging.getLogger(__name__)

KEEP_TRYING = timedelta(days=2)
MAX_DELAY = timedelta(hours=3)  # between two attempts


def queue_email(
    to: str, subject: str, body: str, *, html="", calendar="", urgent=False, expires_at=None,
    only_latest=False,
) -> None:
    """
    Call inside the transaction of the change. After `expires_at` the email is no longer of use.
    `only_latest`: one that still waits, with the same subject, contains a link or code that
    no longer works, so it is dropped.
    """
    now = timezone.now()
    if only_latest:
        QueuedEmail.objects.filter(to=to, subject=subject).delete()
    QueuedEmail.objects.create(
        to=to, subject=subject, body=body, html=html, calendar=calendar, urgent=urgent,
        next_attempt_at=now, expires_at=expires_at or now + KEEP_TRYING,
    )
    if not settings.EMAILS_IN_BACKGROUND:
        transaction.on_commit(send_queued_emails, robust=True)


def forget_address(address: str) -> None:
    """The account is being deleted."""
    QueuedEmail.objects.filter(to=address).delete()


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


def is_stuck(too_long: timedelta) -> bool:
    """
    Whether an email waits that nobody has even tried to send: send_emails does not run, or the
    mail server cannot be used.
    """
    return _due().filter(attempts=0, created_at__lt=timezone.now() - too_long).exists()


def _due():
    """
    Urgent ones first. Of each kind only the oldest for each address, so that "cancelled" never
    comes before "confirmed".
    """
    older = QueuedEmail.objects.filter(
        to=OuterRef("to"), urgent=OuterRef("urgent"), pk__lt=OuterRef("pk"))
    return QueuedEmail.objects.filter(
        ~Exists(older), next_attempt_at__lte=timezone.now()).order_by("-urgent", "pk")


def _send_next(connection) -> bool | None:
    """Whether the next email was sent. None: there is none."""
    server_error = None
    with transaction.atomic():
        email = _due().select_for_update(skip_locked=True).first()
        if email is None:
            return None
        try:
            connection.send_messages([_message(email)])
        except OSError as exc:  # includes all errors of smtplib
            _postpone(email, exc)
            if not isinstance(exc, (SMTPRecipientsRefused, SMTPDataError)):
                server_error = exc  # not only about this email
        except Exception:
            logger.exception("Email %s cannot be sent", email.pk)
            email.delete()
        else:
            email.delete()
            return True
    if server_error:
        raise server_error
    return False


def _message(email: QueuedEmail) -> EmailMultiAlternatives:
    message = EmailMultiAlternatives(
        email.subject, email.body, settings.DEFAULT_FROM_EMAIL, [email.to])
    if email.html:
        message.attach_alternative(email.html, "text/html")
    if email.calendar:
        message.attach("booking.ics", email.calendar, "text/calendar")
    return message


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
            logger.error("Email %s was not delivered in time: %s", email.pk, email.last_error)
            email.delete()
