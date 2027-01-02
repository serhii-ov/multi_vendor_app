"""Step 1 to 2: the 6-digit SMS code."""

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework import status

from users.models import PendingRegistration
from users.sms import SMSDeliveryError, send_sms

from .config import conf
from .email_verification import send_confirmation_email
from .exceptions import RegistrationError
from .sms_limits import count_sms
from .guards import cooldown_left, ensure_not_taken, ensure_usable, get_locked
from .tokens import check_phone_code, generate_phone_code, hash_phone_code

Status = PendingRegistration.Status


def send_phone_code(reg: PendingRegistration) -> None:
    if reg.phone_code_send_count >= conf("PHONE_CODE_MAX_SENDS"):
        raise RegistrationError(
            _("Too many codes requested. Please start the registration again."),
            "too_many_codes", status.HTTP_429_TOO_MANY_REQUESTS,
        )
    wait = cooldown_left(reg.phone_code_sent_at, conf("PHONE_CODE_RESEND_COOLDOWN"))
    if wait:
        raise RegistrationError(
            _("Please wait %(s)d seconds before requesting a new code.") % {"s": wait},
            "resend_cooldown", status.HTTP_429_TOO_MANY_REQUESTS,
        )

    count_sms(reg.phone_number)

    code = generate_phone_code()
    now = timezone.now()
    reg.phone_code_hash = hash_phone_code(reg.pk, code)
    reg.phone_code_sent_at = now
    reg.phone_code_expires_at = now + conf("PHONE_CODE_TTL")
    reg.phone_code_send_count += 1
    reg.phone_code_attempts = 0
    reg.save()

    minutes = int(conf("PHONE_CODE_TTL").total_seconds() // 60)
    body = _("Your verification code is %(code)s. It expires in %(m)d minutes.") % {
        "code": code, "m": minutes,
    }
    try:
        send_sms(reg.phone_number, body)
    except SMSDeliveryError:
        raise RegistrationError(
            _("We could not send an SMS to this number. Check it and try again."),
            "sms_failed", status.HTTP_502_BAD_GATEWAY,
        )
    reg.demo_message = {"text": body, "link": None}  # not stored, see DEMO_MESSAGES


def resend_phone_code(registration_id) -> PendingRegistration:
    with transaction.atomic():
        reg = get_locked(registration_id)
        ensure_usable(reg, Status.AWAITING_PHONE)
        send_phone_code(reg)
    return reg


def verify_phone_code(registration_id, code: str, business=None) -> PendingRegistration:
    """Step 2. On success the email with the confirmation link is sent."""
    
    error = None
    with transaction.atomic():
        reg = get_locked(registration_id)
        ensure_usable(reg, Status.AWAITING_PHONE)

        if reg.phone_code_attempts >= conf("PHONE_CODE_MAX_ATTEMPTS"):
            error = RegistrationError(
                _("Too many wrong codes. Request a new code."),
                "too_many_attempts", status.HTTP_429_TOO_MANY_REQUESTS,
            )
        elif not reg.phone_code_expires_at or timezone.now() >= reg.phone_code_expires_at:
            error = RegistrationError(
                _("The code has expired. Request a new code."), "code_expired"
            )
        elif not check_phone_code(reg.pk, code, reg.phone_code_hash):
            reg.phone_code_attempts += 1
            reg.save(update_fields=["phone_code_attempts"])
            left = conf("PHONE_CODE_MAX_ATTEMPTS") - reg.phone_code_attempts
            error = RegistrationError(
                _("Invalid code. Attempts left: %(n)d.") % {"n": left}, "invalid_code"
            )
    if error:
        raise error

    with transaction.atomic():
        reg = get_locked(registration_id)
        ensure_usable(reg, Status.AWAITING_PHONE)
        ensure_not_taken(reg.email, reg.phone_number)
        reg.phone_verified_at = timezone.now()
        reg.phone_code_hash = ""  # single use
        reg.status = Status.AWAITING_EMAIL
        reg.save()
        send_confirmation_email(reg, business)
    return reg
