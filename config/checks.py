"""What must be set before the site goes online. Runs with "manage.py check --deploy"."""

from urllib.parse import urlsplit

from django.conf import settings
from django.core.checks import Error, Tags, Warning, register
from django.http.request import validate_host


def _is_filled_in(value) -> bool:
    """Not empty, and not the value from .env.example."""
    return bool(value) and "example.com" not in value


@register(Tags.security, deploy=True)
def check_production_settings(app_configs, **kwargs):
    problems = []

    def require(ok, name, why, kind=Error):
        if not ok:
            problems.append(kind(f"{name} is not set for production: {why}", id=f"booking.{name}"))

    for name in ("FRONTEND_URL", "FRONTEND_CONFIRM_URL", "FRONTEND_PASSWORD_RESET_URL"):
        value = getattr(settings, name)
        require(
            _is_filled_in(value) and value.startswith("https://"), name,
            "links in emails need it, starting with https://.")
    require(not settings.DEBUG, "DJANGO_DEBUG", "visitors would see details of errors.")
    host = urlsplit(settings.FRONTEND_URL).hostname
    require(
        host and _is_filled_in(host) and validate_host(host, settings.ALLOWED_HOSTS), "DJANGO_ALLOWED_HOSTS",
        "it must contain the domain of FRONTEND_URL, or every request is refused.")
    database = settings.DATABASES["default"]
    require(  # without a host, PostgreSQL can recognize the user of the system instead
        database["PASSWORD"] or not database["HOST"], "DB_PASSWORD", "the database would refuse the site.")

    require("smtp" in settings.EMAIL_BACKEND, "EMAIL_BACKEND", "no email would reach anyone.")
    require(_is_filled_in(settings.EMAIL_HOST), "EMAIL_HOST", "no email would reach anyone.")
    # Only warnings: a mail server of your own may work without them
    require(
        settings.EMAIL_HOST != "localhost", "EMAIL_HOST",
        "it is this server itself, which needs its own mail server then.", Warning)
    for name in ("EMAIL_HOST_USER", "EMAIL_HOST_PASSWORD"):
        require(getattr(settings, name), name, "most mail servers refuse emails without it.", Warning)
    require("console" not in settings.SMS_BACKEND.lower(), "SMS_BACKEND", "nobody could sign up.")
    if "twilio" in settings.SMS_BACKEND.lower():
        for name in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER"):
            require(getattr(settings, name), name, "nobody could sign up.")
    require(
        _is_filled_in(settings.DEFAULT_FROM_EMAIL) and "localhost" not in settings.DEFAULT_FROM_EMAIL,
        "DEFAULT_FROM_EMAIL", "mail servers would refuse the emails.")
    require(settings.NUM_PROXIES, "NUM_PROXIES", "the limits would count all visitors as one.")
    require(_is_filled_in(settings.ALERT_EMAIL), "ALERT_EMAIL", "nobody would hear about errors.")
    require(
        _is_filled_in(settings.COMPANY_REVIEW_EMAIL), "COMPANY_REVIEW_EMAIL",
        "nobody would hear about complaints and companies to check.", Warning)
    return problems
