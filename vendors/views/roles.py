"""Roles, suspension and transferring the ownership."""

from drf_spectacular.utils import extend_schema
from rest_framework.response import Response

from vendors import services
from vendors.serializers import (
    MemberSerializer,
    MembershipSerializer,
    RoleSerializer,
    TransferOwnershipSerializer,
)

from .base import TeamAPIView


class MemberActionView(TeamAPIView):
    def member_response(self, member):
        return Response(MemberSerializer(member, context={"request": self.request}).data)


class MemberRoleView(MemberActionView):
    @extend_schema(request=RoleSerializer, responses=MemberSerializer)
    def put(self, request, vendor_id, member_id):
        """Make a member an admin or staff. Owner only."""
        self.require_owner()
        role = self.validated(RoleSerializer).validated_data["role"]
        return self.member_response(services.change_role(
            self.get_member(member_id), role, actor=request.user
        ))


class SuspendMemberView(MemberActionView):
    @extend_schema(request=None, responses=MemberSerializer)
    def post(self, request, vendor_id, member_id):
        """Block a member's access without deleting anything. Admins: staff only."""
        member = self.get_member(member_id)
        self.require_can_manage(member)
        return self.member_response(services.suspend_member(member, actor=request.user))


class RestoreMemberView(MemberActionView):
    @extend_schema(request=None, responses=MemberSerializer)
    def post(self, request, vendor_id, member_id):
        """End a suspension. Admins: staff only."""
        member = self.get_member(member_id)
        self.require_can_manage(member)
        return self.member_response(services.restore_member(member, actor=request.user))


class TransferOwnershipView(TeamAPIView):
    throttle_scope = "ownership_transfer"  # limits password guessing with a stolen token

    @extend_schema(request=TransferOwnershipSerializer, responses=MembershipSerializer)
    def post(self, request, vendor_id):
        """Make another member the owner. You become an admin. Owner only, needs the password."""
        self.require_owner()
        data = self.validated(TransferOwnershipSerializer).validated_data
        me = services.transfer_ownership(self.me, self.get_member(data["member_id"]))
        return Response(MembershipSerializer(me).data)
