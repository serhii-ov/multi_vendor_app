"""Who comes when, to whom and for what."""

import uuid

from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateTimeRangeField, RangeOperators
from django.db import models
from django.db.models import F, Func, Q
from django.utils.translation import gettext_lazy as _

from common.validators import no_links_validator, phone_validator
from services.models import Service
from vendors.models import Vendor


class TsTzRange(Func):
    """Without its end, so that one booking can begin when another ends."""

    function = "TSTZRANGE"
    output_field = DateTimeRangeField()


class Booking(models.Model):
    """
    Keeps the name, price and duration the service had, whatever happens to it later.

    The provider is a user, not a member: a person has one calendar for all businesses,
    and the booking outlives their place in the team.
    """

    class Status(models.TextChoices):
        CONFIRMED = "confirmed", _("Confirmed")
        COMPLETED = "completed", _("Completed")
        CANCELLED = "cancelled", _("Cancelled")
        NO_SHOW = "no_show", _("No-show")

    class Side(models.TextChoices):
        CUSTOMER = "customer", _("Customer")
        BUSINESS = "business", _("Business")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    vendor = models.ForeignKey(Vendor, on_delete=models.PROTECT, related_name="bookings")
    service = models.ForeignKey(Service, null=True, on_delete=models.SET_NULL, related_name="bookings")
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="bookings",
        help_text=_("Empty if the business entered the booking, for example after a phone call."),
    )
    guest_name = models.CharField(
        max_length=150, blank=True, default="", validators=[no_links_validator],
        help_text=_("Of a customer without an account, as the business entered it."),
    )
    guest_phone = models.CharField(
        max_length=16, blank=True, default="", validators=[phone_validator],
        help_text=_("Erased by the retention rules once the booking is over."),
    )
    provider = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="provided_bookings"
    )
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    blocked_until = models.DateTimeField(
        help_text=_("The end and the break after it. Nobody else can book the person until then."),
    )
    service_name = models.CharField(max_length=150)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=3)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.CONFIRMED)
    cancelled_by = models.CharField(max_length=10, choices=Side.choices, blank=True, default="")
    cancelled_at = models.DateTimeField(null=True, blank=True)
    remind_at = models.DateTimeField(
        null=True, blank=True, help_text=_("When to email the customer a reminder. Empty: never, or already done."),
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["starts_at"]
        indexes = [
            models.Index(fields=["vendor", "starts_at"]),
            models.Index(fields=["customer", "starts_at"]),
            models.Index(
                fields=["remind_at"], condition=Q(remind_at__isnull=False), name="bookings_remind_at"),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(ends_at__gt=F("starts_at")), name="bookings_end_after_start"),
            models.CheckConstraint(
                condition=Q(blocked_until__gte=F("ends_at")), name="bookings_blocked_after_end"),
            models.CheckConstraint(
                condition=Q(customer__isnull=False, guest_name="", guest_phone="")
                | (Q(customer__isnull=True) & ~Q(guest_name="")),
                name="bookings_customer_or_guest",
            ),
            ExclusionConstraint(
                name="bookings_no_double_booking",
                expressions=[
                    ("provider", RangeOperators.EQUAL),
                    (TsTzRange("starts_at", "blocked_until"), RangeOperators.OVERLAPS),
                ],
                condition=~Q(status="cancelled"),
            ),
        ]

    def __str__(self):
        return f"{self.service_name}, {self.starts_at:%Y-%m-%d %H:%M}"

    @property
    def customer_name(self) -> str:
        return self.customer.get_full_name() if self.customer else self.guest_name

    @property
    def customer_phone(self) -> str:
        return (self.customer.phone_number or "") if self.customer else self.guest_phone


class QueuedEmail(models.Model):
    """Waits for the command send_emails, which deletes it once it is sent. See mail_queue.py."""

    to = models.EmailField()
    subject = models.CharField(max_length=300)
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField()
    last_error = models.CharField(max_length=500, blank=True, default="")

    class Meta:
        ordering = ["pk"]
        indexes = [models.Index(fields=["to"])]

    def __str__(self):
        return self.subject
