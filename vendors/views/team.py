"""Members of a business, and invitations: sent by the owner, received by the current user."""

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response

from vendors import services
from vendors.serializers import (
    InvitationSerializer,
    MemberSerializer,
    MembershipSerializer,
    MyInvitationSerializer,
)

from .base import TeamAPIView, VendorAPIView


class MemberListView(TeamAPIView):
    @extend_schema(responses=MemberSerializer(many=True))
    def get(self, request, vendor_id):
        members = self.vendor.memberships.select_related("user")
        if not self.me.is_manager:
            members = members.filter(suspended_at=None)  # a suspension is confidential
        return Response(MemberSerializer(members, many=True, context={"request": request}).data)


class MemberDetailView(TeamAPIView):
    @extend_schema(request=MemberSerializer(partial=True), responses=MemberSerializer)
    def patch(self, request, vendor_id, member_id):
        """Change a job title. The owner: anyone's; admins: their own and those of staff."""
        member = self.get_member(member_id)
        if member == self.me:
            self.require_manager()
        else:
            self.require_can_manage(member)
        serializer = self.validated(MemberSerializer, member, partial=True)
        title = serializer.validated_data.get("job_title", member.job_title)
        member = services.change_job_title(member, title, actor=request.user)
        return Response(MemberSerializer(member, context={"request": request}).data)

    @extend_schema(responses={204: None})
    def delete(self, request, vendor_id, member_id):
        """Remove a member (admins: staff only), or leave."""
        member = self.get_member(member_id)
        if member != self.me:
            self.require_can_manage(member)
        services.remove_member(member, actor=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class InvitationListView(TeamAPIView):
    """Owner and admins."""

    throttle_scope = "staff_invitation"

    def get_throttles(self):
        # Each POST sends an email; reading the list is free.
        return super().get_throttles() if self.request.method == "POST" else []

    @extend_schema(responses=InvitationSerializer(many=True))
    def get(self, request, vendor_id):
        self.require_manager()
        return Response(InvitationSerializer(services.pending_invitations(self.vendor), many=True).data)

    @extend_schema(request=InvitationSerializer, responses={201: InvitationSerializer})
    def post(self, request, vendor_id):
        self.require_manager()
        data = self.validated(InvitationSerializer).validated_data
        invitation = services.invite_staff(self.vendor, **data, actor=request.user)
        return Response(InvitationSerializer(invitation).data, status=status.HTTP_201_CREATED)


class InvitationDetailView(TeamAPIView):
    @extend_schema(responses={204: None})
    def delete(self, request, vendor_id, invitation_id):
        """Cancel an invitation. Owner and admins."""
        self.require_manager()
        invitation = get_object_or_404(self.vendor.invitations, pk=invitation_id)
        services.cancel_invitation(invitation, actor=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


# -- Invitations received by the current user ------------------------------------- #
class MyInvitationListView(VendorAPIView):
    @extend_schema(operation_id="v1_vendors_my_invitations_list", responses=MyInvitationSerializer(many=True))
    def get(self, request):
        invitations = services.invitations_for(request.user)
        return Response(MyInvitationSerializer(invitations, many=True).data)


class AcceptInvitationView(VendorAPIView):
    @extend_schema(request=None, responses=MembershipSerializer)
    def post(self, request, invitation_id):
        member = services.accept_invitation(request.user, invitation_id)
        return Response(MembershipSerializer(member).data)


class DeclineInvitationView(VendorAPIView):
    @extend_schema(request=None, responses={204: None})
    def post(self, request, invitation_id):
        services.decline_invitation(request.user, invitation_id)
        return Response(status=status.HTTP_204_NO_CONTENT)
