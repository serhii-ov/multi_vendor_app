"""What the views share: error responses, input validation and access to a business."""

from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from rest_framework import permissions
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from vendors import services
from vendors.models import VendorMember


class VendorAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def handle_exception(self, exc):
        if isinstance(exc, services.VendorError):
            return Response({"detail": exc.message, "code": exc.code}, status=exc.http_status)
        return super().handle_exception(exc)

    def validated(self, serializer_class, instance=None, partial=False):
        serializer = serializer_class(
            instance, 
            data=self.request.data, 
            partial=partial, 
            context={"request": self.request, "view": self},
        )
        serializer.is_valid(raise_exception=True)
        return serializer


class TeamAPIView(VendorAPIView):
    """
    Base for /vendors/<vendor_id>/...: only members get in, others see a 404.
    Suspended members get a 403. Sets self.me (the current user's membership) and self.vendor.
    """

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.me = get_object_or_404(
            VendorMember.objects.select_related("vendor__verification"),
            vendor_id=kwargs["vendor_id"], 
            vendor__is_active=True, 
            user=request.user,
        )
        if self.me.is_suspended:
            raise PermissionDenied(_("Your access to this business is suspended."))
        self.vendor = self.me.vendor

    def require_owner(self):
        if not self.me.is_owner:
            raise PermissionDenied(_("Only the owner of the business can do this."))

    def require_manager(self):
        if not self.me.is_manager:
            raise PermissionDenied(_("Only the owner or an admin of the business can do this."))

    def require_can_manage(self, member: VendorMember):
        self.require_manager()
        if not self.me.can_manage(member):
            raise PermissionDenied(_("You cannot do this to this member of the team."))

    def get_member(self, member_id) -> VendorMember:
        return get_object_or_404(
            self.vendor.memberships.select_related("vendor", "user"), 
            pk=member_id
        )
