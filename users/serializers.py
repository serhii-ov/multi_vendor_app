from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from rest_framework.throttling import BaseThrottle
from rest_framework_simplejwt.exceptions import AuthenticationFailed
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer, TokenRefreshSerializer
from rest_framework_simplejwt.settings import api_settings as jwt_settings
from rest_framework_simplejwt.utils import get_md5_hash_password

from audit.services import Action, record
from common.validators import (
    no_links_validator,
    normalize_email,
    normalize_phone,
    phone_validator,
    timezone_validator,
)

from . import services
from .sessions import SessionRefreshToken, ensure_session_active

User = get_user_model()


class RegisterSerializer(serializers.Serializer):
    email = serializers.EmailField()
    phone_number = serializers.CharField(max_length=32)
    first_name = serializers.CharField(max_length=150, validators=[no_links_validator])
    last_name = serializers.CharField(max_length=150, validators=[no_links_validator])
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    password_confirm = serializers.CharField(write_only=True, trim_whitespace=False)
    terms_accepted = serializers.BooleanField()
    language = serializers.ChoiceField(choices=settings.LANGUAGES, default="en")
    timezone = serializers.CharField(max_length=64, default="UTC", validators=[timezone_validator])

    def validate_email(self, value):
        return normalize_email(value)

    def validate_phone_number(self, value):
        value = normalize_phone(value)
        phone_validator(value)
        return value

    def validate_terms_accepted(self, value):
        if value is not True:
            raise serializers.ValidationError(_("You must accept the terms of service."))
        return value

    def validate(self, attrs):
        if attrs["password"] != attrs.pop("password_confirm"):
            raise serializers.ValidationError({"password_confirm": _("Passwords do not match.")})
        candidate = User(
            email=attrs["email"],
            first_name=attrs["first_name"],
            last_name=attrs["last_name"],
        )
        try:
            validate_password(attrs["password"], user=candidate)
        except Exception as exc:  # django ValidationError -> DRF ValidationError
            raise serializers.ValidationError({"password": list(exc.messages)})
        attrs.pop("terms_accepted")
        attrs["password"] = make_password(attrs["password"])
        return attrs


class RegistrationIdSerializer(serializers.Serializer):
    registration_id = serializers.UUIDField()


class SendEmailSerializer(RegistrationIdSerializer):
    # An id and not an address, so that our emails cannot be made to link to other sites.
    business = serializers.UUIDField(
        required=False, allow_null=True,
        help_text="Id of a business. The link in the email then leads back to its page.",
    )


class VerifyPhoneSerializer(SendEmailSerializer):
    code = serializers.RegexField(
        r"^\d{6}$", error_messages={"invalid": _("Enter the 6-digit code.")}
    )


class ConfirmEmailSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=128)
    password = serializers.CharField(
        write_only=True, trim_whitespace=False, help_text=_("The password chosen in step 1."),
    )


class DemoMessageSerializer(serializers.Serializer):
    text = serializers.CharField()
    link = serializers.CharField(allow_null=True)


class RegistrationStatusSerializer(serializers.Serializer):
    registration_id = serializers.UUIDField(source="pk")
    status = serializers.CharField()
    email = serializers.EmailField()
    phone_number = serializers.SerializerMethodField()
    phone_code_expires_at = serializers.DateTimeField()
    expires_at = serializers.DateTimeField()
    demo_message = serializers.SerializerMethodField()

    @extend_schema_field(DemoMessageSerializer(allow_null=True))
    def get_demo_message(self, obj):
        """The SMS or email this request has sent. Always null unless settings.DEMO_MESSAGES is on."""
        return getattr(obj, "demo_message", None) if settings.DEMO_MESSAGES else None

    def get_phone_number(self, obj) -> str:
        # Masked: +380*******67
        p = obj.phone_number
        return p[:4] + "*" * max(len(p) - 6, 0) + p[-2:]


class PasswordRequiredSerializer(serializers.Serializer):
    """Base for actions that ask for the current password again."""

    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_password(self, value):
        if not self.context["request"].user.check_password(value):
            raise serializers.ValidationError(_("Wrong password."), code="wrong_password")
        return value


class LoginSerializer(TokenObtainPairSerializer):
    token_class = SessionRefreshToken
    code = serializers.CharField(
        max_length=32, required=False, allow_blank=True, write_only=True,
        help_text=_("From the authenticator app, or a recovery code, if two-factor login is on."),
    )

    def validate(self, attrs):
        address = BaseThrottle().get_ident(self.context["request"])
        attempt = services.start_login(attrs[self.username_field], address)
        data = super().validate(attrs)  # raises if the login fails
        services.check_second_factor(attempt, self.user, attrs.get("code", ""))
        services.login_succeeded(attempt)
        record(Action.LOGIN, actor=self.user)
        return data


class DeleteAccountSerializer(PasswordRequiredSerializer):
    pass


class ChangeEmailSerializer(PasswordRequiredSerializer):
    email = serializers.EmailField()

    def validate_email(self, value):
        value = normalize_email(value)
        if value == self.context["request"].user.email:
            raise serializers.ValidationError(_("This is already your email address."))
        return value


class ChangePhoneSerializer(PasswordRequiredSerializer):
    phone_number = serializers.CharField(max_length=32)

    def validate_phone_number(self, value):
        value = normalize_phone(value)
        phone_validator(value)
        user = self.context["request"].user
        if value == user.phone_number and user.is_phone_verified:
            raise serializers.ValidationError(_("This is already your phone number."))
        return value


class ContactCodeSerializer(serializers.Serializer):
    code = serializers.RegexField(
        r"^\d{6}$", error_messages={"invalid": _("Enter the 6-digit code.")}
    )


class CodeSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=32, write_only=True)


class PasswordAndCodeSerializer(PasswordRequiredSerializer, CodeSerializer):
    pass


class SessionRefreshSerializer(TokenRefreshSerializer):
    """Rejects refresh tokens of ended sessions, and those older than the password."""

    def validate(self, attrs):
        try:
            data = super().validate(attrs)
            token = self.token_class(attrs["refresh"])
            user = User.objects.get(pk=token[jwt_settings.USER_ID_CLAIM])
        except User.DoesNotExist as exc:  # the row was deleted, not just the account
            raise AuthenticationFailed(_("This session has been ended."), code="session_ended") from exc
        if token.get(jwt_settings.REVOKE_TOKEN_CLAIM) != get_md5_hash_password(user.password):
            raise AuthenticationFailed(
                _("The user's password has been changed."), code="password_changed"
            )
        ensure_session_active(token, user)
        return data


class NewPasswordSerializer(serializers.Serializer):
    """Base: a new password typed twice, checked against the rules for get_user()."""

    new_password = serializers.CharField(write_only=True, trim_whitespace=False)
    new_password_confirm = serializers.CharField(write_only=True, trim_whitespace=False)

    def get_user(self, attrs):
        raise NotImplementedError

    def validate(self, attrs):
        user = self.get_user(attrs)
        if attrs["new_password"] != attrs["new_password_confirm"]:
            raise serializers.ValidationError({"new_password_confirm": _("Passwords do not match.")})
        try:
            validate_password(attrs["new_password"], user=user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"new_password": list(exc.messages)})
        attrs["user"] = user
        return attrs


class ChangePasswordSerializer(NewPasswordSerializer):
    current_password = serializers.CharField(write_only=True, trim_whitespace=False)

    def get_user(self, attrs):
        return self.context["request"].user

    def validate_current_password(self, value):
        if not self.context["request"].user.check_password(value):
            raise serializers.ValidationError(_("Wrong password."), code="wrong_password")
        return value

    def validate(self, attrs):
        if attrs["new_password"] == attrs["current_password"]:
            raise serializers.ValidationError(
                {"new_password": _("Choose a password different from the current one.")}
            )
        return super().validate(attrs)


class PasswordResetSerializer(serializers.Serializer):
    email = serializers.EmailField()


class PasswordResetConfirmSerializer(NewPasswordSerializer):
    uid = serializers.CharField(max_length=128)
    token = serializers.CharField(max_length=128)

    def get_user(self, attrs):
        return services.get_user_for_reset(attrs["uid"], attrs["token"])


class UserSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(source="get_full_name", read_only=True)
    # Not an ImageField: that one decodes any format before validate_avatar() is called.
    avatar = serializers.FileField(required=False, allow_null=True, max_length=100)

    class Meta:
        model = User
        fields = [
            "id", "email", "phone_number", "first_name", "last_name", "full_name",
            "avatar", "timezone", "language", "wants_review_emails",
            "is_email_verified", "is_phone_verified",
            "terms_accepted_at", "terms_version", "created_at",
        ]
        read_only_fields = [
            "id", "email", "phone_number",
            "is_email_verified", "is_phone_verified",
            "terms_accepted_at", "terms_version", "created_at",
        ]

    def validate_avatar(self, value):
        return services.process_avatar(value) if value else None

    def update(self, user, validated_data):
        """
        Saves only the fields that were sent. Saving all of them could write back an old
        password or session_version that has changed since `user` was loaded.
        """
        storage, old_photo = user.avatar.storage, user.avatar.name
        for field, value in validated_data.items():
            setattr(user, field, value)
        with transaction.atomic():
            user.save(update_fields=[*validated_data, "updated_at"])
            if "avatar" in validated_data:
                services.delete_photo_later(storage, old_photo)
        return user
