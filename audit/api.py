"""Shared by the views of users/ and vendors/."""

from rest_framework import generics, serializers
from rest_framework.pagination import PageNumberPagination

from .models import AuditEvent


class AuditEventSerializer(serializers.ModelSerializer):
    actor_name = serializers.CharField(source="actor.get_full_name", default=None, read_only=True)
    target_name = serializers.CharField(source="target.get_full_name", default=None, read_only=True)

    class Meta:
        model = AuditEvent
        fields = ["id", "created_at", "action", "actor_name", "target_name", "details"]
        read_only_fields = fields


class AuditPagination(PageNumberPagination):
    page_size = 30


class AuditListView(generics.ListAPIView):
    serializer_class = AuditEventSerializer
    pagination_class = AuditPagination
