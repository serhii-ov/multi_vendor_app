from datetime import timedelta

from django.conf import settings

DEFAULTS = {
    "PHONE_CODE_TTL": timedelta(minutes=10),
    "PHONE_CODE_MAX_ATTEMPTS": 5,
    "PHONE_CODE_RESEND_COOLDOWN": timedelta(seconds=60),
    "PHONE_CODE_MAX_SENDS": 5,
    "PHONE_CODE_MAX_PER_DAY": 10,  # to one number, over all sign-ups
    "SMS_MAX_PER_HOUR": 200,  # to all numbers: an emergency brake on costs
    "EMAIL_RESEND_COOLDOWN": timedelta(seconds=60),
    "EMAIL_MAX_SENDS": 5,
    "REGISTRATION_TTL": timedelta(hours=24),
    # e.g. "https://app.example.com/register/confirm?token={token}".
    # Empty: the link points straight at the API confirm endpoint.
    "FRONTEND_CONFIRM_URL": settings.REGISTRATION["FRONTEND_CONFIRM_URL"],
}


def conf(name):
    """Read a value from settings.REGISTRATION, falling back to DEFAULTS."""
    return getattr(settings, "REGISTRATION", {}).get(name, DEFAULTS[name])
