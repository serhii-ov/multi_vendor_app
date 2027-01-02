import re

from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from common.money import CURRENCIES
from common.validators import country_validator, normalize_phone, phone_validator
from users.serializers import PasswordRequiredSerializer

from .models import (
    MIDNIGHT,
    StaffInvitation,
    TimeOff,
    Vendor,
    VendorMember,
    VendorVerification,
    WorkingHours,
    has_overlap,
)


class VendorSerializer(serializers.ModelSerializer):
    phone_number = serializers.CharField(max_length=32, required=False, allow_blank=True)
    is_verified = serializers.BooleanField(read_only=True)

    class Meta:
        model = Vendor
        fields = [
            "id", "name", "description", "email", "phone_number", "address",
            "timezone", "currency", "is_verified", "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    def validate_name(self, value):
        return " ".join(value.split())  # one line: the name is used in email subjects

    def validate_address(self, value):
        return " ".join(value.split())

    def validate_currency(self, value):
        # A business may keep one that has gone out of use, such as BGN.
        is_kept = self.instance is not None and value == self.instance.currency
        if value not in CURRENCIES and not is_kept:
            raise serializers.ValidationError(_("This currency does not exist. Use a code such as USD."))
        return value

    def validate_phone_number(self, value):
        value = normalize_phone(value)
        if value:
            phone_validator(value)
        return value


class VerificationSerializer(serializers.ModelSerializer):
    country = serializers.CharField(max_length=2)

    class Meta:
        model = VendorVerification
        fields = [
            "legal_name", "country", "registration_number", "tax_number", "address",
            "status", "review_note", "submitted_at", "reviewed_at",
        ]
        read_only_fields = ["status", "review_note", "submitted_at", "reviewed_at"]

    def validate_legal_name(self, value):
        return " ".join(value.split())

    def validate_country(self, value):
        value = value.upper()
        country_validator(value)
        return value

    def validate_registration_number(self, value):
        value = self._number(value)
        if not value:
            raise serializers.ValidationError(_("Enter the registration number."))
        return value

    def validate_tax_number(self, value):
        return self._number(value)

    @staticmethod
    def _number(value: str) -> str:
        """Written in one way, so that the same company can be found again."""
        return re.sub(r"[\s\-./]", "", value).upper()


class MembershipSerializer(serializers.ModelSerializer):
    """A business as seen by one of its members."""

    member_id = serializers.UUIDField(source="id")
    vendor = VendorSerializer()
    is_suspended = serializers.BooleanField(read_only=True)

    class Meta:
        model = VendorMember
        fields = ["member_id", "role", "job_title", "is_suspended", "vendor"]
        read_only_fields = fields


class MemberSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(source="user.get_full_name", read_only=True)
    avatar = serializers.ImageField(source="user.avatar", read_only=True)
    is_suspended = serializers.BooleanField(read_only=True)

    class Meta:
        model = VendorMember
        fields = ["id", "full_name", "avatar", "role", "job_title", "is_suspended", "created_at"]
        read_only_fields = ["id", "role", "created_at"]


class RoleSerializer(serializers.Serializer):
    role = serializers.ChoiceField(
        choices=[VendorMember.Role.ADMIN, VendorMember.Role.STAFF]
    )


class TransferOwnershipSerializer(PasswordRequiredSerializer):
    member_id = serializers.UUIDField()


class InvitationSerializer(serializers.ModelSerializer):
    """An invitation as seen by the owner."""

    class Meta:
        model = StaffInvitation
        fields = ["id", "email", "job_title", "created_at"]
        read_only_fields = ["id", "created_at"]


class MyInvitationSerializer(serializers.ModelSerializer):
    """An invitation as seen by the invited person."""

    vendor_name = serializers.CharField(source="vendor.name")

    class Meta:
        model = StaffInvitation
        fields = ["id", "vendor_name", "job_title", "created_at"]
        read_only_fields = fields


class IntervalSerializer(serializers.ModelSerializer):
    class Meta:
        model = WorkingHours
        fields = ["weekday", "start_time", "end_time"]

    def validate(self, attrs):
        if attrs["end_time"] != MIDNIGHT and attrs["end_time"] <= attrs["start_time"]:
            raise serializers.ValidationError(
                {"end_time": _("Must be later than the start. Split a night shift into two days.")}
            )
        return attrs


class WorkingHoursSerializer(serializers.Serializer):
    timezone = serializers.CharField(source="vendor.timezone", read_only=True)
    intervals = IntervalSerializer(source="working_hours", many=True, max_length=70)
    affected_bookings = serializers.IntegerField(
        read_only=True, help_text="Only after a change: how many bookings do not fit the work time any more.")

    def validate_intervals(self, intervals):
        if has_overlap((i["weekday"], i["start_time"], i["end_time"]) for i in intervals):
            raise serializers.ValidationError(_("Intervals on the same day must not overlap."))
        return intervals


class TimeOffSerializer(serializers.ModelSerializer):
    affected_bookings = serializers.IntegerField(
        read_only=True, help_text="Only after a change: how many bookings do not fit the work time any more.")

    class Meta:
        model = TimeOff
        fields = ["id", "starts_at", "ends_at", "reason", "created_at", "affected_bookings"]
        read_only_fields = ["id", "created_at"]

    def validate(self, attrs):
        if attrs["ends_at"] <= attrs["starts_at"]:
            raise serializers.ValidationError({"ends_at": _("Must be later than the start.")})
        return attrs
