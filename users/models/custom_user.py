import uuid

from django.conf import settings
from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.models import PermissionsMixin
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from common.validators import (
    no_links_validator,
    normalize_email,
    phone_validator,
    timezone_validator,
)
from users.managers import CustomUserManager


class CustomUser(AbstractBaseUser, PermissionsMixin):
    """
    Platform account. One account can be a customer and, through a separate
    vendor membership model, a member of one or more vendors. Vendor-specific
    data (company, payouts, KYC) belongs on the vendor side, not here.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(_("email address"), unique=True)
    phone_number = models.CharField(
        _("phone number"),
        max_length=16,
        unique=True,
        null=True,  # NULL, not "", so several users can have no phone
        blank=True,
        validators=[phone_validator],
        help_text=_("E.164 format, e.g. +380501234567."),
    )
    first_name = models.CharField(_("first name"), max_length=150, validators=[no_links_validator])
    last_name = models.CharField(_("last name"), max_length=150, validators=[no_links_validator])
    avatar = models.ImageField(upload_to="avatars/%Y/%m/", null=True, blank=True)

    timezone = models.CharField(
        max_length=64, default="UTC", validators=[timezone_validator]
    )
    language = models.CharField(
        max_length=16, choices=settings.LANGUAGES, default="en"
    )

    wants_review_emails = models.BooleanField(
        default=True, help_text=_("May be asked by email for a review after a booking."))

    is_email_verified = models.BooleanField(default=False)
    is_phone_verified = models.BooleanField(default=False)
    terms_accepted_at = models.DateTimeField(null=True, blank=True)
    terms_version = models.CharField(max_length=32, blank=True, default="")

    is_staff = models.BooleanField(
        default=False,
        help_text=_("Designates whether the user can log into the admin site."),
    )
    is_active = models.BooleanField(
        default=True,
        help_text=_("Unset this instead of deleting accounts: bookings and reviews keep their author."),
    )
    block_reason = models.CharField(
        max_length=500, blank=True, default="", editable=False, help_text=_("If an administrator blocked the account."))

    session_version = models.PositiveIntegerField(
        default=0, editable=False, help_text=_("Raised to end all sessions, see users/sessions.py."),
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = CustomUserManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = ["first_name", "last_name"]

    class Meta:
        verbose_name = _("user")
        verbose_name_plural = _("users")
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(Lower("email"), name="users_user_email_ci_unique"),
        ]

    def __str__(self):
        return self.email

    def save(self, *args, **kwargs):
        self.email = normalize_email(self.email)
        if self.phone_number == "":
            self.phone_number = None
        super().save(*args, **kwargs)

    def clean(self):
        super().clean()
        self.email = normalize_email(self.email)

    def get_full_name(self):
        return f"{self.first_name} {self.last_name}".strip()

    def get_short_name(self):
        return self.first_name

    @property
    def is_fully_verified(self) -> bool:
        return self.is_email_verified and self.is_phone_verified

    def accept_terms(self, version: str | None = None) -> None:
        self.terms_accepted_at = timezone.now()
        self.terms_version = version or settings.TERMS_VERSION
