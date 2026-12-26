"""The history of a business, and its data export."""

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response

from audit.api import AuditEventSerializer, AuditPagination
from audit.services import vendor_history
from vendors import services

from .base import TeamAPIView


class VendorHistoryView(TeamAPIView):
    @extend_schema(responses=AuditEventSerializer(many=True))
    def get(self, request, vendor_id):
        """Who changed what, newest first. Owner and admins. Paginated with ?page=."""
        self.require_manager()
        paginator = AuditPagination()
        events = paginator.paginate_queryset(vendor_history(self.vendor), request, view=self)
        return paginator.get_paginated_response(AuditEventSerializer(events, many=True).data)


class VendorExportView(TeamAPIView):
    throttle_scope = "data_export"

    @extend_schema(request=None, responses=OpenApiTypes.OBJECT)
    def post(self, request, vendor_id):
        """All data of the business as JSON. Owner only."""
        self.require_owner()
        return Response(services.export_vendor(self.vendor, request.user))
