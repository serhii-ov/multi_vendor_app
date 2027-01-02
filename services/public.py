"""
The public page of a business: what anyone sees without logging in.

The serializers list every field on purpose and share nothing with those of the team,
so a field added for the team does not become public by accident.
"""

from datetime import timedelta

from django.db.models import Prefetch
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from drf_spectacular.utils import extend_schema, extend_schema_field
from rest_framework import permissions, serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from vendors.models import Vendor, VendorMember

from .free_times import MAX_DAYS_AHEAD, bookable_members, free_times, today_in
from .models import Service


class PublicServiceSerializer(serializers.ModelSerializer):
    provider_ids = serializers.ListField(child=serializers.UUIDField(), read_only=True)

    class Meta:
        model = Service
        fields = ["id", "name", "description", "duration_minutes", "price", "provider_ids"]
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
            "id", "name", "description", "email", "phone_number", "timezone", "currency",
            "is_verified", "services", "staff",
        ]
        read_only_fields = fields

    @extend_schema_field(PublicStaffSerializer(many=True))
    def get_staff(self, vendor):
        members = {m.pk: m for service in vendor.public_services for m in service.providers.all()}
        staff = sorted(members.values(), key=lambda member: member.created_at)
        return PublicStaffSerializer(staff, many=True).data


def public_vendors():
    """Open businesses, with visible services and the people who can be booked."""
    visible = Service.objects.filter(is_hidden=False).prefetch_related(
        Prefetch("providers", queryset=bookable_members().select_related("user"))
    )
    return Vendor.objects.filter(is_active=True).select_related("verification").prefetch_related(
        Prefetch("services", queryset=visible, to_attr="public_services")
    )


class DayQuerySerializer(serializers.Serializer):
    date = serializers.DateField(help_text="A day in the time zone of the business.")


class FreeTimeSerializer(serializers.Serializer):
    starts_at = serializers.DateTimeField()
    provider_ids = serializers.ListField(
        child=serializers.UUIDField(), help_text="Who is free then, of those who provide the service.",
    )


class PublicAPIView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []  # an expired token must not close a public page


class PublicVendorView(PublicAPIView):

    @extend_schema(responses=PublicVendorSerializer)
    def get(self, request, vendor_id):
        """The public page of a business. No login needed; a closed business has none."""
        return Response(PublicVendorSerializer(get_object_or_404(public_vendors(), pk=vendor_id)).data)


class FreeTimesView(PublicAPIView):
    @extend_schema(parameters=[DayQuerySerializer], responses=FreeTimeSerializer(many=True))
    def get(self, request, vendor_id, service_id):
        """Times on one day when the service can be booked. Does not say why others are not free."""
        service = get_object_or_404(
            Service.objects.select_related("vendor"),
            pk=service_id, vendor=vendor_id, vendor__is_active=True, is_hidden=False,
        )
        query = DayQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        day = query.validated_data["date"]
        if day > today_in(service.vendor.timezone) + timedelta(days=MAX_DAYS_AHEAD):
            raise serializers.ValidationError(
                {"date": _("Choose a day within the next %(days)s days.") % {"days": MAX_DAYS_AHEAD}}
            )
        return Response(FreeTimeSerializer(free_times(service, day), many=True).data)
