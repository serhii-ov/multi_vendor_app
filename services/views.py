"""The services of one business. The whole team sees them; the owner and admins edit them."""

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response

from vendors.views.base import TeamAPIView

from . import services
from .serializers import ServiceSerializer


class ServiceAPIView(TeamAPIView):
    def get_service(self, service_id):
        return get_object_or_404(services.services_for(self.me), pk=service_id)

    def data(self, service, many=False):
        """`service` must come from services_for()."""
        return ServiceSerializer(service, many=many, context={"me": self.me}).data


class ServiceListView(ServiceAPIView):
    @extend_schema(responses=ServiceSerializer(many=True))
    def get(self, request, vendor_id):
        """All services, also hidden ones."""
        return Response(self.data(services.services_for(self.me), many=True))

    @extend_schema(request=ServiceSerializer, responses={201: ServiceSerializer})
    def post(self, request, vendor_id):
        """Owner and admins. The price is in the currency of the business."""
        self.require_manager()
        data = self.validated(ServiceSerializer).validated_data
        service = services.create_service(self.vendor, data, actor=request.user)
        return Response(self.data(self.get_service(service.pk)), status=status.HTTP_201_CREATED)


class ServiceDetailView(ServiceAPIView):
    @extend_schema(responses=ServiceSerializer)
    def get(self, request, vendor_id, service_id):
        return Response(self.data(self.get_service(service_id)))

    @extend_schema(request=ServiceSerializer(partial=True), responses=ServiceSerializer)
    def patch(self, request, vendor_id, service_id):
        """Edit, hide or show a service. Owner and admins. Services cannot be deleted."""
        self.require_manager()
        service = self.get_service(service_id)
        data = self.validated(ServiceSerializer, service, partial=True).validated_data
        services.update_service(service, data, actor=request.user)
        return Response(self.data(self.get_service(service_id)))
