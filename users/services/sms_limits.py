"""Limits on SMS codes, against harassing a number and against running up costs."""

import logging
from datetime import timedelta

from django.db.models import Sum
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.utils.translation import gettext as _
from rest_framework import status

from users.models import PhoneQuota

from .config import conf
from .exceptions import RegistrationError
from .guards import cooldown_left

logger = logging.getLogger(__name__)
DAY = timedelta(days=1)


def count_sms(phone_number: str) -> None:
    """
    Call before sending, in the same transaction: the locked row makes simultaneous
    requests for one number wait for each other.
    """
    now = timezone.now()
    number = salted_hmac("users.phone_quota", phone_number, algorithm="sha256").hexdigest()
    PhoneQuota.objects.get_or_create(number=number, defaults={"window_start": now})
    quota = PhoneQuota.objects.select_for_update().get(number=number)
    if quota.window_start <= now - DAY:
        quota.window_start, quota.sent = now, 0

    wait = cooldown_left(quota.last_sent_at, conf("PHONE_CODE_RESEND_COOLDOWN"))
    if wait:
        raise RegistrationError(
            _("Please wait %(s)d seconds before requesting a new code.") % {"s": wait},
            "resend_cooldown", status.HTTP_429_TOO_MANY_REQUESTS,
        )
    if quota.sent >= conf("PHONE_CODE_MAX_PER_DAY"):
        raise RegistrationError(
            _("Too many codes were sent to this number. Try again tomorrow."),
            "too_many_codes", status.HTTP_429_TOO_MANY_REQUESTS,
        )
    # Slightly too high when a number got several codes, which is fine for an emergency brake.
    recent = PhoneQuota.objects.filter(last_sent_at__gt=now - timedelta(hours=1))
    if (recent.aggregate(total=Sum("sent"))["total"] or 0) >= conf("SMS_MAX_PER_HOUR"):
        logger.error("SMS_MAX_PER_HOUR reached: sign-ups are paused. An attack, or raise the limit.")
        raise RegistrationError(
            _("We cannot send SMS codes right now. Please try again later."),
            "sms_unavailable", status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    quota.sent += 1
    quota.last_sent_at = now
    quota.save()


def purge_phone_quotas() -> int:
    return PhoneQuota.objects.filter(window_start__lte=timezone.now() - DAY).delete()[0]
