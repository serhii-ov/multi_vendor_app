from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .models import Service
from .services import providers_without_hours


class ServiceSerializer(serializers.ModelSerializer):
    provider_ids = serializers.ListField(
        child=serializers.UUIDField(), required=False, max_length=500,
        help_text="Ids of the team members who provide the service.",
    )

    providers_without_hours = serializers.SerializerMethodField(
        help_text="Ids of those who cannot be booked until they set their working hours. "
                  "Staff only see their own.",
    )

    class Meta:
        model = Service
        fields = [
            "id", "name", "description", "duration_minutes", "break_minutes", "price",
            "provider_ids", "providers_without_hours", "is_hidden", "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    @extend_schema_field(serializers.ListField(child=serializers.UUIDField()))
    def get_providers_without_hours(self, service):
        return providers_without_hours(service, self.context["me"])

    def validate_name(self, value):
        return " ".join(value.split())  # one line, as the name of a business
