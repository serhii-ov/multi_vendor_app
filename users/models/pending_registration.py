import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from common.validators import (
    phone_validator,
    timezone_validator,
)


class PendingRegistration(models.Model):
    """
    Sign-up in progress. The real CustomUser row is created only once both the
    phone and the email are confirmed, so abandoned sign-ups never hold an
    email or phone number hostage and never appear as half-made accounts.

    Once completed, the personal data is erased here, because the user has it. The row
    stays until it expires, only to answer "already completed".
    """

    class Status(models.TextChoices):
        AWAITING_PHONE = "awaiting_phone", _("Awaiting phone code")
        AWAITING_EMAIL = "awaiting_email", _("Awaiting email confirmation")
        COMPLETED = "completed", _("Completed")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.AWAITING_PHONE
    )

    email = models.EmailField()
    phone_number = models.CharField(max_length=16, validators=[phone_validator])
    first_name = models.CharField(max_length=150)
    last_name = models.CharField(max_length=150)
    password = models.CharField(max_length=128)  # already hashed
    language = models.CharField(max_length=16, choices=settings.LANGUAGES, default="en")
    timezone = models.CharField(max_length=64, default="UTC", validators=[timezone_validator])
    terms_version = models.CharField(max_length=32)

    # Step 1: SMS code (stored as an HMAC, never in clear text)
    phone_code_hash = models.CharField(max_length=64, blank=True, default="")
    phone_code_expires_at = models.DateTimeField(null=True, blank=True)
    phone_code_sent_at = models.DateTimeField(null=True, blank=True)
    phone_code_send_count = models.PositiveSmallIntegerField(default=0)
    phone_code_attempts = models.PositiveSmallIntegerField(default=0)
    phone_verified_at = models.DateTimeField(null=True, blank=True)

    # Step 2: email link (stored as a SHA-256 of the token)
    email_token_hash = models.CharField(
        max_length=64, blank=True, default="", db_index=True
    )
    email_sent_at = models.DateTimeField(null=True, blank=True)
    email_send_count = models.PositiveSmallIntegerField(default=0)
    email_verified_at = models.DateTimeField(null=True, blank=True)

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="registration",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["email"]),
            models.Index(fields=["phone_number"]),
            models.Index(fields=["expires_at"]),
        ]

    def __str__(self):
        return f"{self.email} ({self.status})"

    def erase_personal_data(self) -> None:
        """Does not save."""
        self.email = self.phone_number = self.first_name = self.last_name = ""
        self.password = self.phone_code_hash = self.email_token_hash = ""

    @property
    def is_expired(self) -> bool:
        return timezone.now() >= self.expires_at
