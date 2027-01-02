from rest_framework import serializers

from .models import Review

PUBLIC = ["id", "rating", "text", "created_at", "edited_at", "answer", "answered_at"]


class WriteReviewSerializer(serializers.ModelSerializer):
    class Meta:
        model = Review
        fields = ["rating", "text"]


class AnswerSerializer(serializers.Serializer):
    answer = serializers.CharField(max_length=2000)


class ReportSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500)


class MyReviewSerializer(serializers.ModelSerializer):
    """A review as its author sees it."""

    booking_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = Review
        fields = [*PUBLIC, "booking_id", "status", "note"]
        read_only_fields = fields


class MyReviewsSerializer(serializers.Serializer):
    reviews = MyReviewSerializer(many=True)
    open = serializers.ListField(
        child=serializers.UUIDField(), help_text="Ids of the bookings whose review can be written or changed now.")


class PublicReviewSerializer(serializers.ModelSerializer):
    """What everyone sees. Every field is listed on purpose."""

    author = serializers.SerializerMethodField(help_text="Only the first name. Empty: the account is deleted.")

    class Meta:
        model = Review
        fields = [*PUBLIC, "author"]
        read_only_fields = fields

    def get_author(self, review) -> str:
        customer = review.booking.customer
        return customer.first_name if customer.is_active else ""


class VendorReviewSerializer(serializers.ModelSerializer):
    """A published review as the owner and admins see it, who know the booking anyway."""

    customer_name = serializers.CharField(source="booking.customer_name", read_only=True)
    service_name = serializers.CharField(source="booking.service_name", read_only=True)
    starts_at = serializers.DateTimeField(source="booking.starts_at", read_only=True)
    can_report = serializers.BooleanField(read_only=True)

    class Meta:
        model = Review
        fields = [*PUBLIC, "customer_name", "service_name", "starts_at", "reported_at", "can_report"]
        read_only_fields = fields
