import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def env_bool(name, default=False):
    return os.getenv(name, str(default)).lower() in ("1", "true", "yes", "on")


def env_list(name, default=""):
    return [v.strip() for v in os.getenv(name, default).split(",") if v.strip()]


SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]
DEBUG = env_bool("DJANGO_DEBUG", False)
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")

# How many proxies (such as nginx) are in front of Django. With 0 their headers are
# ignored, because anyone could forge them.
NUM_PROXIES = int(os.getenv("NUM_PROXIES", "0"))

# --------------------------------------------------------------------------- #
# HTTPS: on in production, off in development
# --------------------------------------------------------------------------- #
HTTPS = env_bool("DJANGO_HTTPS", not DEBUG)
SECURE_SSL_REDIRECT = HTTPS
SESSION_COOKIE_SECURE = HTTPS
CSRF_COOKIE_SECURE = HTTPS
# Browsers refuse plain HTTP for this long, and it cannot be taken back. Start with an
# hour; once HTTPS works reliably, raise it to 31536000 (a year).
SECURE_HSTS_SECONDS = int(os.getenv("DJANGO_HSTS_SECONDS", "3600")) if HTTPS else 0
if NUM_PROXIES:
    # The proxy talks to Django over HTTP and says here what the browser used. It must
    # always set this header itself, see HOW_TO_RUN.txt.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
# Other sites on subdomains, and a list built into browsers: not ours to decide here.
SILENCED_SYSTEM_CHECKS = ["security.W005", "security.W021"]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",

    "rest_framework",
    "rest_framework_simplejwt",
    "drf_spectacular",
    "drf_spectacular_sidecar",
    'django_extensions',

    "users.apps.UsersConfig",
    "vendors.apps.VendorsConfig",
    "categories.apps.CategoriesConfig",
    "services.apps.ServicesConfig",
    "bookings.apps.BookingsConfig",
    "audit.apps.AuditConfig",
    "outbox.apps.OutboxConfig",
    "reviews.apps.ReviewsConfig",
    "complaints.apps.ComplaintsConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"


DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("DB_NAME", "multivendor_db"),
        "USER": os.environ.get("DB_USER", "multivendort_user"),
        "PASSWORD": os.environ.get("DB_PASSWORD",),
        "HOST": os.environ.get("DB_HOST", "127.0.0.1"),
        "PORT": os.environ.get("DB_PORT", "5432"),
    }
}

AUTH_USER_MODEL = "users.CustomUser"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

PASSWORD_RESET_TIMEOUT = 60 * 60  # seconds a password reset link is valid

LANGUAGE_CODE = "en"
LANGUAGES = [
    ("en", "English"),
    ("uk", "Ukrainian"),
    ("de", "German"),
    ("fr", "French"),
    ("es", "Spanish"),
    ("pl", "Polish"),
]
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "users.sessions.SessionJWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "NUM_PROXIES": NUM_PROXIES,  # whose IP address the limits count
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.ScopedRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {
        "registration": os.getenv("THROTTLE_REGISTRATION", "10/hour"),
        "registration_code": os.getenv("THROTTLE_REGISTRATION_CODE", "20/hour"),
        "password_change": os.getenv("THROTTLE_PASSWORD_CHANGE", "10/hour"),
        "password_reset": os.getenv("THROTTLE_PASSWORD_RESET", "10/hour"),
        "password_reset_confirm": os.getenv("THROTTLE_PASSWORD_RESET_CONFIRM", "20/hour"),
        "contact_change": os.getenv("THROTTLE_CONTACT_CHANGE", "10/hour"),
        "contact_change_confirm": os.getenv("THROTTLE_CONTACT_CHANGE_CONFIRM", "30/hour"),
        "two_factor": os.getenv("THROTTLE_TWO_FACTOR", "20/hour"),
        "data_export": os.getenv("THROTTLE_DATA_EXPORT", "10/hour"),
        "account_deletion": os.getenv("THROTTLE_ACCOUNT_DELETION", "5/hour"),
        "company_verification": os.getenv("THROTTLE_COMPANY_VERIFICATION", "10/hour"),
        "ownership_transfer": os.getenv("THROTTLE_OWNERSHIP_TRANSFER", "5/hour"),
        "staff_invitation": os.getenv("THROTTLE_STAFF_INVITATION", "30/hour"),
        "booking": os.getenv("THROTTLE_BOOKING", "20/hour"),
        "review": os.getenv("THROTTLE_REVIEW", "20/hour"),
        "complaint": os.getenv("THROTTLE_COMPLAINT", "5/hour"),
    },
}

# Failed logins allowed within WINDOW, for the API and the admin (users/services/login.py).
LOGIN_LIMIT = {
    "WINDOW": timedelta(minutes=15),
    "PER_ACCOUNT_AND_ADDRESS": 5,  # one person mistyping, or guessing
    "PER_ACCOUNT": 20,  # one account attacked from many addresses
    "PER_ADDRESS": 50,  # many accounts attacked from one address; an office may share one
}

# How long data is kept. Applied by "manage.py apply_retention_rules", which must run daily;
# invitations also stop working on time without it.
RETENTION = {
    "INVITATION": timedelta(days=30),  # not answered
    "TIME_OFF": timedelta(days=365),  # after it ended; the reasons can be about health
    "CLOSED_BUSINESS": timedelta(days=365),  # after closing; it can be reopened until then
    "ACCOUNT_ACTIVITY": timedelta(days=180),  # logins, password changes, ...
    "BUSINESS_HISTORY": timedelta(days=730),
    "CLOSED_COMPLAINT": timedelta(days=365),  # after we have dealt with it
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "USER_ID_FIELD": "id",
    # Changing the password ends all sessions. The library checks access tokens only;
    # our serializer adds the same check for refresh tokens.
    "CHECK_REVOKE_TOKEN": True,
    "TOKEN_REFRESH_SERIALIZER": "users.serializers.SessionRefreshSerializer",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Booking Marketplace API",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    # Other "role" and "status" fields offer different choices, so these need names.
    "ENUM_NAME_OVERRIDES": {
        "MemberRoleEnum": "vendors.models.VendorMember.Role",
        "BookingStatusEnum": "bookings.models.Booking.Status",
        "CompanyStatusEnum": "vendors.models.VendorVerification.Status",
    },
    "SWAGGER_UI_DIST": "SIDECAR",
    "SWAGGER_UI_FAVICON_HREF": "SIDECAR",
    "REDOC_DIST": "SIDECAR",
}

# --------------------------------------------------------------------------- #
# Email / SMS
# --------------------------------------------------------------------------- #
EMAIL_BACKEND = os.getenv("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
EMAIL_HOST = os.getenv("EMAIL_HOST", "localhost")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
EMAIL_TIMEOUT = 10  # seconds
# True: emails wait until "manage.py send_emails --watch" sends them, which must always run.
# False, for development: they are sent at once, while the person waits. Only reminders need the command.
EMAILS_IN_BACKGROUND = env_bool("EMAILS_IN_BACKGROUND", not DEBUG)
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", "no-reply@localhost")

# Gets an email when a company, a review or a complaint is waiting in the admin site. Empty: no email.
COMPANY_REVIEW_EMAIL = os.getenv("COMPANY_REVIEW_EMAIL", "")

# Gets an email when something breaks on the server, see common/alerts.py. Empty: no email.
ALERT_EMAIL = os.getenv("ALERT_EMAIL", "")

# Everything goes to the log of the server, and errors to ALERT_EMAIL too. The level stays at
# WARNING: some libraries would otherwise log what they send, such as SMS codes.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"line": {"format": "{levelname} {name}: {message}", "style": "{"}},
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "line"},
        "alert": {"class": "common.alerts.AlertHandler", "level": "ERROR"},
    },
    "root": {"handlers": ["console", "alert"], "level": "WARNING"},
    "loggers": {
        "django": {"handlers": [], "level": "INFO", "propagate": True},
        # Strangers trying addresses at random, not an error of ours
        "django.security.DisallowedHost": {"handlers": [], "level": "CRITICAL", "propagate": False},
    },
}

# For demonstrations: the sign-up, profile and "Forgot your password?" pages show the SMS codes and
# emails themselves. Anyone could then use a phone number or email that is not theirs, and take over
# any account, so it never works in production.
DEMO_MESSAGES = DEBUG and env_bool("DEMO_MESSAGES")

SMS_BACKEND = os.getenv("SMS_BACKEND", "users.sms.ConsoleSMSBackend")
TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID", "")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "")
TWILIO_FROM_NUMBER = os.getenv("TWILIO_FROM_NUMBER", "")

# --------------------------------------------------------------------------- #
# Registration
# --------------------------------------------------------------------------- #
# Saved with each new account. Change it together with the text in frontend/src/pages/TermsPage.tsx.
TERMS_VERSION = "2027-01"

# Emails link to its pages. Empty: no links.
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5173" if DEBUG else "").rstrip("/")

# The frontend page opened from the password reset email. Required in production.
FRONTEND_PASSWORD_RESET_URL = os.getenv(
    "FRONTEND_PASSWORD_RESET_URL",
    "http://localhost:5173/password/reset?uid={uid}&token={token}" if DEBUG else "",
)

# The frontend page opened from the sign-up email. It asks for the password and POSTs it with
# the token to /api/v1/auth/register/confirm-email/. Required in production.
FRONTEND_CONFIRM_URL = os.getenv(
    "FRONTEND_CONFIRM_URL",
    "http://localhost:5173/register/confirm?token={token}" if DEBUG else "",
)

REGISTRATION = {
    "PHONE_CODE_TTL": timedelta(minutes=10),
    "PHONE_CODE_MAX_ATTEMPTS": 5,
    "PHONE_CODE_RESEND_COOLDOWN": timedelta(seconds=60),
    "PHONE_CODE_MAX_SENDS": 5,
    "PHONE_CODE_MAX_PER_DAY": 10,  # to one number, over all sign-ups
    # To all numbers: an emergency brake on costs. Raise it as the number of sign-ups grows.
    "SMS_MAX_PER_HOUR": int(os.getenv("SMS_MAX_PER_HOUR", "200")),
    "EMAIL_RESEND_COOLDOWN": timedelta(seconds=60),
    "EMAIL_MAX_SENDS": 5,
    "REGISTRATION_TTL": timedelta(hours=24),
}
