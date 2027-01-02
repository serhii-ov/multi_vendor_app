"""The business itself."""

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from common.validators import (
    currency_validator, no_links_validator, phone_validator, timezone_validator,
    )


class Vendor(models.Model):
    """A business. Its owner and staff are linked through VendorMember."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(_("name"), max_length=150, validators=[no_links_validator])
    description = models.TextField(_("description"), max_length=2000, blank=True, default="")
    email = models.EmailField(_("contact email"), blank=True, default="")
    phone_number = models.CharField(
        _("contact phone number"), max_length=16, blank=True, default="",
        validators=[phone_validator],
    )
    address = models.CharField(
        _("address"), max_length=300, blank=True, default="",
        help_text=_("Where customers come to. Public, unlike the registered address of the company."),
    )
    timezone = models.CharField(
        max_length=64, validators=[timezone_validator],
        help_text=_("Working hours of all members are in this time zone."),
    )
    currency = models.CharField(max_length=3, validators=[currency_validator])
    is_active = models.BooleanField(
        default=True, help_text=_("Unset this instead of deleting businesses."),
    )
    blocked_at = models.DateTimeField(
        null=True, blank=True, editable=False, help_text=_("Closed by an administrator, not by its owner."))
    block_reason = models.CharField(max_length=500, blank=True, default="", editable=False)
    closed_at = models.DateTimeField(null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    members = models.ManyToManyField(
        settings.AUTH_USER_MODEL, through="VendorMember", related_name="vendors"
    )

    class Meta:
        ordering = ["name", "created_at"]

    def __str__(self):
        return self.name

    @property
    def is_verified(self) -> bool:
        """Whether an administrator has checked the company behind the business."""
        verification = getattr(self, "verification", None)
        return verification is not None and verification.status == verification.Status.APPROVED

    def save(self, *args, **kwargs):
        if self.is_active:
            self.closed_at = None
        elif self.closed_at is None:
            self.closed_at = timezone.now()
        super().save(*args, **kwargs)
