"""Changing the email or phone number of an account, confirmed with a code sent to the new one."""

import logging
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework import status

from audit.services import Action, forget_email, record
from users.models import ContactChange
from users.sms import SMSDeliveryError, send_sms

from .config import conf
from .exceptions import RegistrationError
from .guards import cooldown_left
from .mail import send_user_mail
from .sms_limits import count_sms
from .tokens import check_phone_code, generate_phone_code, hash_phone_code

logger = logging.getLogger(__name__)
User = get_user_model()
Kind = ContactChange.Kind
DAY = timedelta(days=1)
FIELDS = {  # the value, and whether it is confirmed
    Kind.EMAIL: ("email", "is_email_verified"),
    Kind.PHONE: ("phone_number", "is_phone_verified"),
}


def start_contact_change(user, kind: str, new_value: str) -> dict:
    """
    Send a code to the new, normalized address or number. Check the password before.

    Returns the message with the code: only for demonstrations, see DEMO_MESSAGES.
    """
    _ensure_free(user, kind, new_value)
    now = timezone.now()
    with transaction.atomic():
        ContactChange.objects.get_or_create(user=user, kind=kind, defaults={"window_start": now})
        change = ContactChange.objects.select_for_update().get(user=user, kind=kind)
        _count_code(change, now)
        is_new = change.new_value != new_value

        code = generate_phone_code()
        change.new_value = new_value
        change.code_hash = hash_phone_code(change.pk, code)
        change.sent_at = now
        change.attempts = 0
        change.save()
        if kind == Kind.PHONE:
            text = _send_sms(new_value, code)
        else:
            text = _send_email(user, new_value, code)
            if is_new:  # the owner of the account can still stop it
                transaction.on_commit(
                    lambda: send_user_mail(
                        user, _("Someone asked to change your email address"), "email_change_requested"
                    ),
                    robust=True,
                )
    return {"text": text, "link": None}


def confirm_contact_change(user, kind: str, code: str):
    """Save the new address or number. Returns the changed user."""
    error = None
    with transaction.atomic():
        change = ContactChange.objects.select_for_update().filter(user=user, kind=kind).first()
        if change is None or not change.new_value:
            error = RegistrationError(
                _("There is nothing to confirm. Start again."), "not_started", status.HTTP_409_CONFLICT
            )
        elif change.attempts >= conf("PHONE_CODE_MAX_ATTEMPTS"):
            error = RegistrationError(
                _("Too many wrong codes. Request a new code."), "too_many_attempts",
                status.HTTP_429_TOO_MANY_REQUESTS,
            )
        elif timezone.now() >= change.sent_at + conf("PHONE_CODE_TTL"):
            error = RegistrationError(_("The code has expired. Request a new code."), "code_expired")
        elif not check_phone_code(change.pk, code, change.code_hash):
            change.attempts += 1
            change.save(update_fields=["attempts"])
            left = conf("PHONE_CODE_MAX_ATTEMPTS") - change.attempts
            error = RegistrationError(
                _("Invalid code. Attempts left: %(n)d.") % {"n": left}, "invalid_code"
            )
        else:
            user = _apply(user, change)
    if error:  # raised here, so that the counted attempt is saved
        raise error
    logger.info("User %s changed their %s", user.pk, kind)
    return user


def cancel_contact_changes(user) -> None:
    """The rows stay: they count the codes sent."""
    ContactChange.objects.filter(user=user).update(new_value="", code_hash="")


def purge_contact_changes() -> int:
    return ContactChange.objects.filter(window_start__lte=timezone.now() - DAY).delete()[0]


# -- helpers ------------------------------------------------------------------ #
def _apply(user, change: ContactChange):
    kind, new_value = change.kind, change.new_value
    field, verified = FIELDS[kind]
    user = User.objects.select_for_update().get(pk=user.pk)
    _ensure_free(user, kind, new_value)  # someone may have signed up with it meanwhile
    old_email = user.email
    setattr(user, field, new_value)
    setattr(user, verified, True)
    try:
        with transaction.atomic():
            user.save(update_fields=[field, verified, "updated_at"])
    except IntegrityError:
        raise _taken(kind)
    change.new_value = change.code_hash = ""  # the code works once
    change.save(update_fields=["new_value", "code_hash"])

    if kind == Kind.EMAIL:
        # Deleting the account later could no longer find the old address there.
        forget_email(old_email)
        record(Action.EMAIL_CHANGED, actor=user)
        subject = _("Your email address was changed")
    else:
        record(Action.PHONE_CHANGED, actor=user)
        subject = _("Your phone number was changed")
    transaction.on_commit(
        lambda: send_user_mail(user, subject, "contact_changed", {"kind": kind}, to=old_email),
        robust=True,
    )
    return user


def _count_code(change: ContactChange, now) -> None:
    if change.window_start <= now - DAY:
        change.window_start, change.sent = now, 0
    is_phone = change.kind == Kind.PHONE
    wait = cooldown_left(
        change.sent_at, conf("PHONE_CODE_RESEND_COOLDOWN" if is_phone else "EMAIL_RESEND_COOLDOWN")
    )
    if wait:
        raise RegistrationError(
            _("Please wait %(s)d seconds before requesting a new code.") % {"s": wait},
            "resend_cooldown", status.HTTP_429_TOO_MANY_REQUESTS,
        )
    if change.sent >= conf("PHONE_CODE_MAX_SENDS" if is_phone else "EMAIL_MAX_SENDS"):
        raise RegistrationError(
            _("Too many codes requested. Try again tomorrow."),
            "too_many_codes", status.HTTP_429_TOO_MANY_REQUESTS,
        )
    change.sent += 1


def _ensure_free(user, kind: str, new_value: str) -> None:
    field, _verified = FIELDS[kind]
    if User.objects.filter(**{f"{field}__iexact": new_value}).exclude(pk=user.pk).exists():
        raise _taken(kind)


def _taken(kind: str) -> RegistrationError:
    if kind == Kind.EMAIL:
        message, code = _("A user with this email already exists."), "email_taken"
    else:
        message, code = _("A user with this phone number already exists."), "phone_taken"
    return RegistrationError(message, code, status.HTTP_409_CONFLICT)


def _minutes() -> int:
    return int(conf("PHONE_CODE_TTL").total_seconds() // 60)


def _send_sms(phone_number: str, code: str) -> str:
    count_sms(phone_number)
    body = _("Your verification code is %(code)s. It expires in %(m)d minutes.") % {
        "code": code, "m": _minutes(),
    }
    try:
        send_sms(phone_number, body)
    except SMSDeliveryError:
        raise RegistrationError(
            _("We could not send an SMS to this number. Check it and try again."),
            "sms_failed", status.HTTP_502_BAD_GATEWAY,
        )
    return body


def _send_email(user, address: str, code: str) -> str:
    subject = _("Confirm your new email address")
    body = send_user_mail(
        user, subject, "email_change_code",
        {"code": code, "minutes": _minutes()}, to=address,
    )
    return f"{subject}\n\n{body.strip()}"
