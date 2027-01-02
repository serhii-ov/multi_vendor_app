"""The regular week and time off of a member."""

from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from vendors import services
from vendors.serializers import TimeOffSerializer, WorkingHoursSerializer

from .base import TeamAPIView


class WorkTimeAPIView(TeamAPIView):
    """Members manage their own work time. The owner and admins see everyone's, but cannot change it."""

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.member = self.get_member(kwargs["member_id"])
        if self.member == self.me:
            return
        if request.method not in permissions.SAFE_METHODS:
            raise PermissionDenied(_("You can only change your own work time."))
        self.require_manager()


class WorkingHoursView(WorkTimeAPIView):
    @extend_schema(responses=WorkingHoursSerializer)
    def get(self, request, vendor_id, member_id):
        return Response(WorkingHoursSerializer(self.member).data)

    @extend_schema(request=WorkingHoursSerializer, responses=WorkingHoursSerializer)
    def put(self, request, vendor_id, member_id):
        """Replace the whole week. weekday: 0 = Monday. A day without intervals is a day off."""
        data = self.validated(WorkingHoursSerializer).validated_data
        self.member.affected_bookings = services.set_working_hours(self.member, data["working_hours"])
        return Response(WorkingHoursSerializer(self.member).data)


class TimeOffListView(WorkTimeAPIView):
    @extend_schema(responses=TimeOffSerializer(many=True))
    def get(self, request, vendor_id, member_id):
        return Response(TimeOffSerializer(self.member.time_off.all(), many=True).data)

    @extend_schema(request=TimeOffSerializer, responses={201: TimeOffSerializer})
    def post(self, request, vendor_id, member_id):
        data = self.validated(TimeOffSerializer).validated_data
        time_off, affected = services.add_time_off(self.member, **data)
        time_off.affected_bookings = affected
        return Response(TimeOffSerializer(time_off).data, status=status.HTTP_201_CREATED)


class TimeOffDetailView(WorkTimeAPIView):
    @extend_schema(responses={204: None})
    def delete(self, request, vendor_id, member_id, time_off_id):
        get_object_or_404(self.member.time_off, pk=time_off_id).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
