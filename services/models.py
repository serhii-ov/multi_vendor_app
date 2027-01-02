"""What a business offers, and who in the team provides it."""

import uuid

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from categories.models import Category
from common.validators import no_links_validator
from vendors.models import Vendor, VendorMember

MIN_DURATION = 5
MAX_DURATION = 24 * 60
MAX_BREAK = 4 * 60


class Service(models.Model):
    """
    Services are hidden, never deleted by the business: old bookings still show them.
    The price is in the currency of the business.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    vendor = models.ForeignKey(Vendor, on_delete=models.CASCADE, related_name="services")
    name = models.CharField(_("name"), max_length=150, validators=[no_links_validator])
    description = models.TextField(_("description"), max_length=2000, blank=True, default="")
    category = models.ForeignKey(
        Category, on_delete=models.PROTECT, null=True, blank=True, related_name="services",
        verbose_name=_("category"),
    )
    duration_minutes = models.PositiveSmallIntegerField(
        _("duration in minutes"),
        validators=[MinValueValidator(MIN_DURATION), MaxValueValidator(MAX_DURATION)],
    )
    break_minutes = models.PositiveSmallIntegerField(
        _("break after it, in minutes"), default=0, validators=[MaxValueValidator(MAX_BREAK)],
        help_text=_("Before the next booking of the same person, for example for cleaning."),
    )
    price = models.DecimalField(
        _("price"), max_digits=10, decimal_places=2, validators=[MinValueValidator(0)],
    )
    providers = models.ManyToManyField(
        VendorMember, blank=True, related_name="services",
        help_text=_("Members of the same business. Those who leave it are removed."),
    )
    is_hidden = models.BooleanField(
        default=False, help_text=_("A hidden service cannot be booked."),
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(duration_minutes__gte=MIN_DURATION, duration_minutes__lte=MAX_DURATION),
                name="services_duration_in_range",
            ),
            models.CheckConstraint(condition=Q(break_minutes__lte=MAX_BREAK), name="services_break_in_range"),
            models.CheckConstraint(condition=Q(price__gte=0), name="services_price_not_negative"),
        ]

    def __str__(self):
        return self.name

    @property
    def provider_ids(self) -> list[uuid.UUID]:
        return [member.pk for member in self.providers.all()]
