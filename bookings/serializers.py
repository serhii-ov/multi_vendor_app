from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework import serializers

from common.validators import no_links_validator, normalize_phone, phone_validator

from .models import Booking

COMMON = [
    "id", "service_id", "service_name", "starts_at", "ends_at", "price", "currency", "status", "cancelled_by",
    "provider_name",
]


class SeenPriceSerializer(serializers.Serializer):
    price = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=False,
        help_text="The price the customer saw or heard. If it has changed since, nothing is booked.",
    )
    currency = serializers.CharField(max_length=3, required=False, help_text="Of that price.")

    def validate(self, data):
        """Adds `seen_price`. 500 UAH and 500 EUR are not the same price."""
        if ("price" in data) != ("currency" in data):
            raise serializers.ValidationError(_("Send the price and its currency together."))
        data["seen_price"] = (data["price"], data["currency"]) if "price" in data else None
        return data


class CreateBookingSerializer(SeenPriceSerializer):
    service_id = serializers.UUIDField()
    starts_at = serializers.DateTimeField()
    provider_id = serializers.UUIDField(
        required=False, allow_null=True, help_text="As in the public page. Empty: anyone who is free.",
    )


class MoveSerializer(serializers.Serializer):
    starts_at = serializers.DateTimeField()
    provider_id = serializers.UUIDField(
        required=False, allow_null=True,
        help_text="Empty: the same person if they are free then, or else anyone. Staff keep their bookings.",
    )


class EnterBookingSerializer(SeenPriceSerializer):
    """A booking the business enters for a customer without an account."""

    service_id = serializers.UUIDField()
    starts_at = serializers.DateTimeField()
    provider_id = serializers.UUIDField(
        required=False, allow_null=True,
        help_text="Id of a member. Empty: anyone who is free. Staff can only book themselves.",
    )
    customer_name = serializers.CharField(max_length=150, validators=[no_links_validator])
    customer_phone = serializers.CharField(max_length=32, required=False, allow_blank=True)

    def validate_customer_name(self, value):
        return " ".join(value.split())

    def validate_customer_phone(self, value):
        value = normalize_phone(value)
        if value:
            phone_validator(value)
        return value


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

    service_id = serializers.UUIDField(read_only=True, allow_null=True)
    provider_name = serializers.CharField(source="provider.get_full_name", read_only=True)
    vendor = BookingVendorSerializer(read_only=True)

    class Meta:
        model = Booking
        fields = [*COMMON, "vendor"]
        read_only_fields = fields


class VendorBookingSerializer(serializers.ModelSerializer):
    """A booking as the business sees it."""

    service_id = serializers.UUIDField(read_only=True, allow_null=True)
    provider_name = serializers.CharField(source="provider.get_full_name", read_only=True)
    customer_name = serializers.CharField(read_only=True)
    has_account = serializers.SerializerMethodField(
        help_text="False: entered by the business. The customer gets no emails and cannot cancel."
    )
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
            *COMMON, "customer_name", "customer_phone", "has_account", "outside_work_time", "no_longer_provides",
        ]
        read_only_fields = fields

    def get_customer_phone(self, booking) -> str | None:
        return (booking.customer_phone or None) if booking.ends_at > timezone.now() else None

    def get_has_account(self, booking) -> bool:
        return booking.customer_id is not None


class StatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=[Booking.Status.CANCELLED, Booking.Status.COMPLETED, Booking.Status.NO_SHOW]
    )
