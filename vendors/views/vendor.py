"""Listing, creating and editing businesses."""

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response

from vendors import services
from vendors.serializers import MembershipSerializer, VendorSerializer

from .base import TeamAPIView, VendorAPIView


class VendorListView(VendorAPIView):
    @extend_schema(responses=MembershipSerializer(many=True))
    def get(self, request):
        """Businesses the current user owns or works for."""
        memberships = request.user.vendor_memberships.filter(
            vendor__is_active=True
        ).select_related("vendor__verification")
        return Response(MembershipSerializer(memberships, many=True).data)

    @extend_schema(
            request=VendorSerializer, 
            responses={201: MembershipSerializer},
            )
    def post(self, request):
        """Create a business. The current user becomes its owner."""
        member = services.create_vendor(
            request.user, 
            self.validated(VendorSerializer).validated_data
        )
        return Response(
            MembershipSerializer(member).data, 
            status=status.HTTP_201_CREATED,
            )


class VendorDetailView(TeamAPIView):
    @extend_schema(responses=MembershipSerializer)
    def get(self, request, vendor_id):
        return Response(MembershipSerializer(self.me).data)

    @extend_schema(
            request=VendorSerializer(partial=True), 
            responses=MembershipSerializer,
            )
    def patch(self, request, vendor_id):
        """Owner and admins."""
        self.require_manager()
        serializer = self.validated(VendorSerializer, self.vendor, partial=True)
        services.update_vendor(self.vendor, serializer.validated_data, actor=request.user)
        return Response(MembershipSerializer(self.me).data)
