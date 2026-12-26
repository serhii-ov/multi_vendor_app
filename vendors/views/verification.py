"""The company behind a business."""

from drf_spectacular.utils import extend_schema
from rest_framework.response import Response

from vendors import services
from vendors.serializers import VerificationSerializer

from .base import TeamAPIView


class VerificationView(TeamAPIView):
    throttle_scope = "company_verification"

    def get_throttles(self):
        return super().get_throttles() if self.request.method == "PUT" else []

    @extend_schema(responses=VerificationSerializer)
    def get(self, request, vendor_id):
        """The company details and the state of the review. Owner and admins."""
        self.require_manager()
        return Response(VerificationSerializer(services.verification_of(self.vendor)).data)

    @extend_schema(request=VerificationSerializer, responses=VerificationSerializer)
    def put(self, request, vendor_id):
        """Send the details for review; this also replaces verified ones. Owner only."""
        self.require_owner()
        data = self.validated(VerificationSerializer).validated_data
        verification = services.submit_company(self.vendor, data, actor=request.user)
        return Response(VerificationSerializer(verification).data)
