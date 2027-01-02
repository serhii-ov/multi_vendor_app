"""What customers say about a business after a booking."""

import uuid

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from bookings.models import Booking
from vendors.models import Vendor


class Review(models.Model):
    """One for each booking. Its author is the customer of the booking."""

    class Status(models.TextChoices):
        PENDING = "pending", _("Waiting for our check")
        PUBLISHED = "published", _("Published")
        REMOVED = "removed", _("Removed")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    booking = models.OneToOneField(Booking, on_delete=models.CASCADE, related_name="review")
    vendor = models.ForeignKey(Vendor, on_delete=models.CASCADE, related_name="reviews")
    rating = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    text = models.TextField(max_length=2000, blank=True, default="")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PUBLISHED)
    created_at = models.DateTimeField()
    edited_at = models.DateTimeField(null=True, blank=True, help_text=_("By the customer."))

    answer = models.TextField(max_length=2000, blank=True, default="")
    answered_at = models.DateTimeField(
        null=True, blank=True, help_text=_("Set without an answer: we have removed it."))

    reported_at = models.DateTimeField(null=True, blank=True, help_text=_("By the business."))
    report_reason = models.CharField(max_length=500, blank=True, default="")
    checked_at = models.DateTimeField(
        null=True, blank=True, help_text=_("When an administrator last decided about the review."))
    note = models.CharField(
        max_length=500, blank=True, default="", help_text=_("The reason, if we have removed it. The customer sees it."))

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["vendor", "status", "-created_at"])]
        constraints = [
            models.CheckConstraint(condition=Q(rating__gte=1, rating__lte=5), name="reviews_rating_1_to_5"),
        ]

    def __str__(self):
        return f"{self.rating}/5, {self.created_at:%Y-%m-%d}"

    @property
    def version(self) -> str:
        """Changes when the customer changes the text, so nobody approves what they have not read."""
        return (self.edited_at or self.created_at).isoformat()

    @property
    def can_report(self) -> bool:
        """Once. What an administrator has accepted is settled."""
        return self.reported_at is None and self.checked_at is None
