"""Two-factor login with an authenticator app, and recovery codes for a lost phone."""

import hmac
import logging
import re
import secrets
import time

import pyotp
import segno
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.utils.translation import gettext as _
from rest_framework import status

from audit.services import Action, record
from users.models import LoginAttempt, TwoFactor

from .exceptions import RegistrationError
from .mail import send_user_mail

logger = logging.getLogger(__name__)

ISSUER = "Booking Marketplace"
STEP = 30  # seconds, the standard of authenticator apps
RECOVERY_CODES = 10


def two_factor_of(user) -> TwoFactor | None:
    """The confirmed second factor, if the user has one."""
    return TwoFactor.objects.filter(user=user, confirmed_at__isnull=False).first()


def set_up_two_factor(user) -> dict:
    """Step 1: a new secret for the app. Changes nothing about logging in yet."""
    if two_factor_of(user):
        raise RegistrationError(
            _("Two-factor login is already on."), "already_enabled", status.HTTP_409_CONFLICT
        )
    secret = pyotp.random_base32()
    TwoFactor.objects.update_or_create(
        user=user, defaults={"secret": secret, "last_step": 0, "recovery_codes": []}
    )
    url = pyotp.TOTP(secret).provisioning_uri(name=user.email, issuer_name=ISSUER)
    qr_code = segno.make(url, micro=False).svg_data_uri(scale=5, light="white")
    return {"secret": secret, "url": url, "qr_code": qr_code}


def enable_two_factor(user, code: str) -> list[str]:
    """Step 2: a code proves that the app works. Returns the recovery codes, only this once."""
    with transaction.atomic():
        two_factor = TwoFactor.objects.select_for_update().filter(user=user).first()
        if two_factor is None or two_factor.confirmed_at:
            raise RegistrationError(
                _("Start setting up two-factor login first."), "not_set_up", status.HTTP_409_CONFLICT
            )
        if not _use_app_code(two_factor, code):
            raise _wrong_code(status.HTTP_400_BAD_REQUEST)
        two_factor.confirmed_at = timezone.now()
        codes = _new_recovery_codes(two_factor)
        record(Action.TWO_FACTOR_ENABLED, actor=user)
        _notify(user, _("Two-factor login was turned on"), True)
    return codes


def disable_two_factor(user, code: str) -> None:
    with transaction.atomic():
        _require_code(user, code).delete()
        record(Action.TWO_FACTOR_DISABLED, actor=user)
        _notify(user, _("Two-factor login was turned off"), False)


def renew_recovery_codes(user, code: str) -> list[str]:
    with transaction.atomic():
        codes = _new_recovery_codes(_require_code(user, code))
        record(Action.RECOVERY_CODES_CHANGED, actor=user)
    return codes


def check_second_factor(attempt: LoginAttempt, user, code: str) -> None:
    """Call after the password was right. A wrong code counts as a failed login."""
    if two_factor_of(user) is None:
        return
    if not code:
        # Not a guess, so not a failure. Earlier failures stay, or codes could be guessed forever.
        attempt.delete()
        raise RegistrationError(
            _("Enter the code from your authenticator app."), "two_factor_required",
            status.HTTP_401_UNAUTHORIZED,
        )
    if not _use_code(user, code):
        raise _wrong_code(status.HTTP_401_UNAUTHORIZED)


# -- helpers ------------------------------------------------------------------ #
def _wrong_code(http_status) -> RegistrationError:
    return RegistrationError(
        _("Wrong code, or it was already used. Wait for the next one."), "invalid_code", http_status
    )


def _require_code(user, code: str) -> TwoFactor:
    if two_factor_of(user) is None:
        raise RegistrationError(
            _("Two-factor login is off."), "not_enabled", status.HTTP_409_CONFLICT
        )
    if not _use_code(user, code):
        raise _wrong_code(status.HTTP_400_BAD_REQUEST)
    return TwoFactor.objects.select_for_update().get(user=user)


def _use_code(user, code: str) -> bool:
    """Accepts a code from the app or a recovery code. Either works once."""
    with transaction.atomic():
        two_factor = TwoFactor.objects.select_for_update().get(user=user)
        if _use_app_code(two_factor, code):
            return True
        hashed = _hash(user, code)
        if hashed not in two_factor.recovery_codes:
            return False
        two_factor.recovery_codes = [c for c in two_factor.recovery_codes if c != hashed]
        two_factor.save(update_fields=["recovery_codes"])
        logger.info("User %s used a recovery code", user.pk)
        return True


def _use_app_code(two_factor: TwoFactor, code: str) -> bool:
    code = re.sub(r"\s", "", code)
    totp = pyotp.TOTP(two_factor.secret, interval=STEP)
    now = int(time.time()) // STEP
    for step in (now - 1, now, now + 1):  # clocks of phones are not exact
        if step > two_factor.last_step and hmac.compare_digest(
            totp.at(step * STEP).encode(), code.encode()
        ):
            two_factor.last_step = step
            two_factor.save(update_fields=["last_step"])
            return True
    return False


def _new_recovery_codes(two_factor: TwoFactor) -> list[str]:
    raw = [secrets.token_hex(5) for _n in range(RECOVERY_CODES)]
    two_factor.recovery_codes = [_hash(two_factor.user, code) for code in raw]
    two_factor.save()
    return [f"{code[:5]}-{code[5:]}" for code in raw]


def _hash(user, code: str) -> str:
    code = re.sub(r"[\s-]", "", code).lower()
    return salted_hmac(f"users.recovery_code.{user.pk}", code, algorithm="sha256").hexdigest()


def _notify(user, subject: str, enabled: bool) -> None:
    transaction.on_commit(
        lambda: send_user_mail(user, subject, "two_factor_changed", {"enabled": enabled}), robust=True
    )
