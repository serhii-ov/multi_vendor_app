"""
The public page of a business: what anyone sees without logging in.

The serializers list every field on purpose and share nothing with those of the team,
so a field added for the team does not become public by accident.
"""

from django.db.models import Prefetch
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema, extend_schema_field
from rest_framework import permissions, serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from vendors.models import Vendor, VendorMember

from .models import Service


class PublicServiceSerializer(serializers.ModelSerializer):
    category = serializers.CharField(source="category.name", read_only=True, default=None, allow_null=True)
    provider_ids = serializers.ListField(child=serializers.UUIDField(), read_only=True)

    class Meta:
        model = Service
        fields = ["id", "name", "description", "category", "duration_minutes", "price", "provider_ids"]
        read_only_fields = fields


class PublicStaffSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(source="user.get_full_name", read_only=True)
    avatar = serializers.ImageField(source="user.avatar", read_only=True)

    class Meta:
        model = VendorMember
        fields = ["id", "full_name", "avatar", "job_title"]
        read_only_fields = fields


class PublicVendorSerializer(serializers.ModelSerializer):
    is_verified = serializers.BooleanField(read_only=True)
    services = PublicServiceSerializer(source="public_services", many=True, read_only=True)
    staff = serializers.SerializerMethodField(help_text="Those who provide at least one of the services.")

    class Meta:
        model = Vendor
        fields = [
            "id", "name", "description", "email", "phone_number", "address", "timezone", "currency",
            "is_verified", "services", "staff",
        ]
        read_only_fields = fields

    @extend_schema_field(PublicStaffSerializer(many=True))
    def get_staff(self, vendor):
        members = {m.pk: m for service in vendor.public_services for m in service.providers.all()}
        staff = sorted(members.values(), key=lambda member: member.created_at)
        return PublicStaffSerializer(staff, many=True).data


def bookable_members():
    """Suspended people and blocked accounts cannot be booked."""
    return VendorMember.objects.filter(suspended_at=None, user__is_active=True)


def public_vendors():
    """Open businesses, with visible services and the people who can be booked."""
    visible = Service.objects.filter(is_hidden=False).select_related("category").prefetch_related(
        Prefetch("providers", queryset=bookable_members().select_related("user"))
    )
    return Vendor.objects.filter(is_active=True).select_related("verification").prefetch_related(
        Prefetch("services", queryset=visible, to_attr="public_services")
    )


class PublicAPIView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []  # an expired token must not close a public page


class PublicVendorView(PublicAPIView):

    @extend_schema(responses=PublicVendorSerializer)
    def get(self, request, vendor_id):
        """The public page of a business. No login needed; a closed business has none."""
        return Response(PublicVendorSerializer(get_object_or_404(public_vendors(), pk=vendor_id)).data)
