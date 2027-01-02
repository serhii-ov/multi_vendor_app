from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, serializers, status
from rest_framework.response import Response

from vendors.models import Vendor
from vendors.views.base import VendorAPIView

from .models import Complaint
from .services import complain


class ComplaintSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(required=False, help_text="Required without a login, ignored otherwise.")

    class Meta:
        model = Complaint
        fields = ["reason", "text", "email"]

    def validate(self, data):
        if self.context["request"].user.is_authenticated:
            data.pop("email", None)  # we have a checked one
        elif not data.get("email"):
            raise serializers.ValidationError({"email": [_("Enter your email address, so that we can answer.")]})
        return data


class ComplaintView(VendorAPIView):
    permission_classes = [permissions.AllowAny]
    throttle_scope = "complaint"

    @extend_schema(request=ComplaintSerializer, responses={201: None})
    def post(self, request, vendor_id):
        """Tell the administrators that a business breaks the rules. No login needed."""
        vendor = get_object_or_404(Vendor, pk=vendor_id, is_active=True)
        data = self.validated(ComplaintSerializer).validated_data
        complain(vendor, request.user if request.user.is_authenticated else None, data)
        return Response(status=status.HTTP_201_CREATED)
