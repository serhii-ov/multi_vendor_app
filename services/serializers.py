from rest_framework import serializers

from .models import Service


class ServiceSerializer(serializers.ModelSerializer):
    provider_ids = serializers.ListField(
        child=serializers.UUIDField(), required=False, max_length=500,
        help_text="Ids of the team members who provide the service.",
    )

    class Meta:
        model = Service
        fields = [
            "id", "name", "description", "duration_minutes", "break_minutes", "price",
            "provider_ids", "is_hidden", "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    def validate_name(self, value):
        return " ".join(value.split())  # one line, as the name of a business
