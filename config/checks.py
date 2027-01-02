"""What must be set before the site goes online. Runs with "manage.py check --deploy"."""

from django.conf import settings
from django.core.checks import Error, Tags, Warning, register


@register(Tags.security, deploy=True)
def check_production_settings(app_configs, **kwargs):
    problems = []

    def require(ok, name, why, kind=Error):
        if not ok:
            problems.append(kind(f"{name} is not set for production: {why}", id=f"booking.{name}"))

    for name in ("FRONTEND_URL", "FRONTEND_CONFIRM_URL", "FRONTEND_PASSWORD_RESET_URL"):
        value = getattr(settings, name)
        require(
            value.startswith("https://") and "example.com" not in value, name, "links in emails need it.")
    require("smtp" in settings.EMAIL_BACKEND, "EMAIL_BACKEND", "no email would reach anyone.")
    require("console" not in settings.SMS_BACKEND.lower(), "SMS_BACKEND", "nobody could sign up.")
    require(
        "localhost" not in settings.DEFAULT_FROM_EMAIL and "example.com" not in settings.DEFAULT_FROM_EMAIL,
        "DEFAULT_FROM_EMAIL", "mail servers would refuse the emails.")
    require(settings.NUM_PROXIES, "NUM_PROXIES", "the limits would count all visitors as one.")
    require(settings.ALERT_EMAIL, "ALERT_EMAIL", "nobody would hear about errors.")
    require(
        settings.COMPANY_REVIEW_EMAIL, "COMPANY_REVIEW_EMAIL",
        "nobody would hear about complaints and companies to check.", Warning)
    return problems
