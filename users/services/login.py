"""Limiting failed logins, and ending all sessions of a user."""

import logging
import math

from django.conf import settings
from django.db.models import F
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.utils.translation import gettext as _
from rest_framework import status

from audit.services import Action, record
from common.validators import normalize_email
from users.models import LoginAttempt

from .exceptions import RegistrationError

logger = logging.getLogger(__name__)


def start_login(email: str, address: str) -> LoginAttempt:
    """
    Call before checking the password, and login_succeeded() if it was right.

    The attempt is saved first and counts as failed until then, so many requests at the
    same moment cannot get past the limit. Do not call this inside a transaction that is
    rolled back when the login fails. Unknown emails are limited too: otherwise the
    limit would show which accounts exist.
    """
    now = timezone.now()
    window = settings.LOGIN_LIMIT["WINDOW"]
    LoginAttempt.objects.filter(created_at__lte=now - window).delete()

    attempt = LoginAttempt.objects.create(
        account=_hash(normalize_email(email)), address=_hash(address), created_at=now
    )
    account, address = {"account": attempt.account}, {"address": attempt.address}
    waits = [
        _wait(attempt, now, settings.LOGIN_LIMIT["PER_ACCOUNT_AND_ADDRESS"], **account, **address),
        _wait(attempt, now, settings.LOGIN_LIMIT["PER_ACCOUNT"], **account),
        _wait(attempt, now, settings.LOGIN_LIMIT["PER_ADDRESS"], **address),
    ]
    if any(waits):
        attempt.delete()  # attempts during a block do not make it longer
        logger.warning("Login blocked: too many failed attempts")
        raise RegistrationError(
            _("Too many failed login attempts. Try again in %(m)d min.")
            % {"m": math.ceil(max(waits) / 60)},
            "login_blocked", status.HTTP_429_TOO_MANY_REQUESTS,
        )
    return attempt


def login_succeeded(attempt: LoginAttempt) -> None:
    """Forget the typos of this person. Failures from other addresses still count."""
    LoginAttempt.objects.filter(account=attempt.account, address=attempt.address).delete()


def forget_failed_logins(email: str) -> None:
    """After a password change the old guesses no longer matter."""
    LoginAttempt.objects.filter(account=_hash(normalize_email(email))).delete()


def end_all_sessions(user) -> None:
    """Every JWT issued so far stops working (see users/sessions.py)."""
    type(user).objects.filter(pk=user.pk).update(session_version=F("session_version") + 1)
    record(Action.LOGOUT_ALL, actor=user)
    logger.info("All sessions of user %s ended", user.pk)


def _wait(attempt, now, limit: int, **filters) -> float:
    """Seconds until fewer than `limit` other failures are left, or 0."""
    failures = list(
        LoginAttempt.objects.filter(**filters).exclude(pk=attempt.pk)
        .order_by("-created_at").values_list("created_at", flat=True)[:limit]
    )
    if len(failures) < limit:
        return 0
    return max(1, (failures[-1] + settings.LOGIN_LIMIT["WINDOW"] - now).total_seconds())


def _hash(value: str) -> str:
    return salted_hmac("users.login_attempt", value, algorithm="sha256").hexdigest()
