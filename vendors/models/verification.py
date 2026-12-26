"""The company behind a business, checked by a platform administrator."""

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from common.validators import country_validator
from .vendor import Vendor


class VendorVerification(models.Model):
    class Status(models.TextChoices):
        NOT_SUBMITTED = "not_submitted", _("Not submitted")  # never stored
        PENDING = "pending", _("Pending")
        APPROVED = "approved", _("Approved")
        REJECTED = "rejected", _("Rejected")

    vendor = models.OneToOneField(Vendor, on_delete=models.CASCADE, related_name="verification")
    legal_name = models.CharField(_("legal name"), max_length=200)
    country = models.CharField(_("country"), max_length=2, validators=[country_validator])
    registration_number = models.CharField(_("registration number"), max_length=50)
    tax_number = models.CharField(_("tax or VAT number"), max_length=50, blank=True, default="")
    address = models.CharField(_("registered address"), max_length=300)

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    submitted_at = models.DateTimeField(default=timezone.now)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    review_note = models.CharField(
        _("note to the owner"), max_length=500, blank=True, default="",
        help_text=_("Required when rejecting. The owner and admins of the business see it."),
    )

    class Meta:
        ordering = ["submitted_at"]
        indexes = [models.Index(fields=["country", "registration_number"])]

    def __str__(self):
        return f"{self.legal_name} ({self.get_status_display()})"
