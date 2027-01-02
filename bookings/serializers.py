from django.utils import timezone
from rest_framework import serializers

from .models import Booking

COMMON = [
    "id", "service_name", "starts_at", "ends_at", "price", "currency", "status", "cancelled_by",
    "provider_name",
]


class CreateBookingSerializer(serializers.Serializer):
    service_id = serializers.UUIDField()
    starts_at = serializers.DateTimeField()
    provider_id = serializers.UUIDField(
        required=False, allow_null=True, help_text="As in the public page. Empty: anyone who is free.",
    )
    price = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=False,
        help_text="The price the customer saw. If it has changed since, nothing is booked.",
    )


class WhenSerializer(serializers.Serializer):
    when = serializers.ChoiceField(
        choices=["upcoming", "past"], default="upcoming", help_text="Past ones include cancelled ones.",
    )


class BookingVendorSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    email = serializers.CharField()
    phone_number = serializers.CharField()
    address = serializers.CharField()
    timezone = serializers.CharField()
    is_active = serializers.BooleanField(help_text="A closed business has no public page.")


class MyBookingSerializer(serializers.ModelSerializer):
    """A booking as its customer sees it."""

    provider_name = serializers.CharField(source="provider.get_full_name", read_only=True)
    vendor = BookingVendorSerializer(read_only=True)

    class Meta:
        model = Booking
        fields = [*COMMON, "vendor"]
        read_only_fields = fields


class VendorBookingSerializer(serializers.ModelSerializer):
    """A booking as the business sees it."""

    provider_name = serializers.CharField(source="provider.get_full_name", read_only=True)
    customer_name = serializers.CharField(source="customer.get_full_name", read_only=True)
    customer_phone = serializers.SerializerMethodField(
        help_text="Only until the time of the booking is over, also if it was cancelled."
    )
    outside_work_time = serializers.BooleanField(
        read_only=True, help_text="The person now has time off or other hours. Decide what to do.",
    )

    no_longer_provides = serializers.BooleanField(
        read_only=True, help_text="The person was taken off this service after it was booked.",
    )

    class Meta:
        model = Booking
        fields = [
            *COMMON, "customer_name", "customer_phone", "outside_work_time", "no_longer_provides",
        ]
        read_only_fields = fields

    def get_customer_phone(self, booking) -> str | None:
        return booking.customer.phone_number if booking.ends_at > timezone.now() else None


class StatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=[Booking.Status.CANCELLED, Booking.Status.COMPLETED, Booking.Status.NO_SHOW]
    )
