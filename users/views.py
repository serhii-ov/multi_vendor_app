from django.conf import settings
from django.db import transaction
from django.utils.translation import gettext as _
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import generics, permissions, serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView

from audit.api import AuditListView
from audit.services import account_activity

from . import services
from .models import ContactChange, PendingRegistration
from .serializers import (
    ChangeEmailSerializer,
    ChangePasswordSerializer,
    ChangePhoneSerializer,
    CodeSerializer,
    ConfirmEmailSerializer,
    ContactCodeSerializer,
    DeleteAccountSerializer,
    DemoMessageSerializer,
    LoginSerializer,
    PasswordAndCodeSerializer,
    PasswordRequiredSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetSerializer,
    RegisterSerializer,
    RegistrationIdSerializer,
    RegistrationStatusSerializer, SendEmailSerializer,
    UserSerializer,
    VerifyPhoneSerializer,
)
from .services import RegistrationError
from .sessions import SessionRefreshToken


def error_response(exc: RegistrationError) -> Response:
    return Response({"detail": exc.message, "code": exc.code}, status=exc.http_status)


class ServiceErrorMixin:
    def handle_exception(self, exc):
        if isinstance(exc, RegistrationError):
            return error_response(exc)
        return super().handle_exception(exc)


class RegistrationView(ServiceErrorMixin, APIView):
    """Base for the public endpoints: registration and password reset."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_scope = "registration"


class RegisterView(RegistrationView):
    """Step 1: submit sign-up data and accept the terms; a 6-digit code is sent by SMS."""

    @extend_schema(
            request=RegisterSerializer, 
            responses={201: RegistrationStatusSerializer},
            )
    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reg = services.start_registration(serializer.validated_data)
        return Response(RegistrationStatusSerializer(reg).data, status=status.HTTP_201_CREATED)


class ResendPhoneCodeView(RegistrationView):
    throttle_scope = "registration_code"

    @extend_schema(
            request=RegistrationIdSerializer, 
            responses={200: RegistrationStatusSerializer},
            )
    def post(self, request):
        serializer = RegistrationIdSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reg = services.resend_phone_code(serializer.validated_data["registration_id"])
        return Response(RegistrationStatusSerializer(reg).data)


class VerifyPhoneView(RegistrationView):
    """Step 2: enter the 6-digit SMS code; a confirmation link is sent by email."""

    throttle_scope = "registration_code"

    @extend_schema(
            request=VerifyPhoneSerializer, 
            responses={200: RegistrationStatusSerializer},
            )
    def post(self, request):
        serializer = VerifyPhoneSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reg = services.verify_phone_code(**serializer.validated_data)
        return Response(RegistrationStatusSerializer(reg).data)


class ResendConfirmationEmailView(RegistrationView):
    @extend_schema(
            request=SendEmailSerializer, 
            responses={200: RegistrationStatusSerializer},
            )
    def post(self, request):
        serializer = SendEmailSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reg = services.resend_confirmation_email(**serializer.validated_data)
        return Response(RegistrationStatusSerializer(reg).data)


class RegistrationStatusView(RegistrationView):
    @extend_schema(responses={200: RegistrationStatusSerializer})
    def get(self, request, registration_id):
        try:
            reg = PendingRegistration.objects.get(pk=registration_id)
        except PendingRegistration.DoesNotExist:
            return Response({"detail": "Registration not found.", "code": "not_found"}, status=404)
        return Response(RegistrationStatusSerializer(reg).data)


completed_response = inline_serializer(
    "RegistrationCompleted",
    fields={
        "detail": serializers.CharField(),
        "user": UserSerializer(),
        "access": serializers.CharField(),
        "refresh": serializers.CharField(),
    },
)


class ConfirmEmailView(RegistrationView):
    """
    Step 3: completes the registration and returns JWT tokens to log the user in.

    The frontend page opened from the email sends the token and the password chosen in
    step 1. There is no GET: opening a link must never create an account, see confirm_email().
    """

    throttle_scope = "registration_code"  # a mistyped password must not use up the sign-ups

    @extend_schema(request=ConfirmEmailSerializer, responses={200: completed_response})
    def post(self, request):
        serializer = ConfirmEmailSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = services.confirm_email(**serializer.validated_data)
        refresh = SessionRefreshToken.for_user(user)
        return Response({
            "detail": "Registration completed.",
            "user": UserSerializer(user, context={"request": request}).data,
            "access": str(refresh.access_token),
            "refresh": str(refresh),
        })


class MeView(generics.RetrieveUpdateAPIView):
    serializer_class = UserSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ["get", "patch", "head", "options"]

    def get_object(self):
        return self.request.user


# 200 with the message that was sent, only if settings.DEMO_MESSAGES is on
contact_change_responses = {204: None, 200: DemoMessageSerializer}


class ContactChangeView(ServiceErrorMixin, APIView):
    """Base for changing the email or phone number in two steps."""

    permission_classes = [permissions.IsAuthenticated]
    kind: ContactChange.Kind

    def validated(self, serializer_class):
        serializer = serializer_class(data=self.request.data, context={"request": self.request})
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data

    def start(self, new_value):
        message = services.start_contact_change(self.request.user, self.kind, new_value)
        if settings.DEMO_MESSAGES:
            return Response(DemoMessageSerializer(message).data)
        return Response(status=status.HTTP_204_NO_CONTENT)

    def confirm(self):
        code = self.validated(ContactCodeSerializer)["code"]
        user = services.confirm_contact_change(self.request.user, self.kind, code)
        return Response(UserSerializer(user, context={"request": self.request}).data)


class ChangeEmailView(ContactChangeView):
    throttle_scope = "contact_change"  # limits password guessing with a stolen token
    kind = ContactChange.Kind.EMAIL

    @extend_schema(request=ChangeEmailSerializer, responses=contact_change_responses)
    def post(self, request):
        """Step 1: send a code to the new address. Repeat it to get a new code."""
        email = self.validated(ChangeEmailSerializer)["email"]
        return self.start(email)


class ConfirmNewEmailView(ContactChangeView):
    throttle_scope = "contact_change_confirm"
    kind = ContactChange.Kind.EMAIL

    @extend_schema(request=ContactCodeSerializer, responses=UserSerializer)
    def post(self, request):
        """Step 2: the code from the email. Only now the address changes."""
        return self.confirm()


class ChangePhoneView(ContactChangeView):
    throttle_scope = "contact_change"
    kind = ContactChange.Kind.PHONE

    @extend_schema(request=ChangePhoneSerializer, responses=contact_change_responses)
    def post(self, request):
        """Step 1: send a code to the new number. Repeat it to get a new code."""
        phone_number = self.validated(ChangePhoneSerializer)["phone_number"]
        return self.start(phone_number)


class ConfirmNewPhoneView(ContactChangeView):
    throttle_scope = "contact_change_confirm"
    kind = ContactChange.Kind.PHONE

    @extend_schema(request=ContactCodeSerializer, responses=UserSerializer)
    def post(self, request):
        """Step 2: the code from the SMS. Only now the number changes."""
        return self.confirm()


class LoginView(ServiceErrorMixin, TokenObtainPairView):
    """Log in with email and password. Too many failed attempts are blocked for a while (429)."""

    serializer_class = LoginSerializer


class LogoutAllView(APIView):
    """End all sessions of the current user, including this one."""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        services.end_all_sessions(request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ChangePasswordView(APIView):
    """Change the password. Ends all sessions and returns tokens for a new one."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = "password_change"  # limits password guessing with a stolen token

    @extend_schema(
        request=ChangePasswordSerializer,
        responses={200: inline_serializer("NewSession", fields={
            "access": serializers.CharField(), "refresh": serializers.CharField(),
        })},
    )
    def post(self, request):
        serializer = ChangePasswordSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        services.set_password(request.user, serializer.validated_data["new_password"])
        refresh = SessionRefreshToken.for_user(request.user)
        return Response({"access": str(refresh.access_token), "refresh": str(refresh)})


detail_response = inline_serializer("Detail", fields={"detail": serializers.CharField()})


class PasswordResetView(RegistrationView):
    """
    Email a password reset link. The answer is the same if there is no such account, and
    `demo_message` is null, unless settings.DEMO_MESSAGES is on.
    """

    throttle_scope = "password_reset"

    @extend_schema(request=PasswordResetSerializer, responses={200: inline_serializer(
        "PasswordResetAnswer", fields={
            "detail": serializers.CharField(), "demo_message": DemoMessageSerializer(allow_null=True),
        },
    )})
    def post(self, request):
        serializer = PasswordResetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        message = services.request_password_reset(serializer.validated_data["email"])
        return Response({
            "detail": _("If an account with this email exists, we have sent a link to reset its password."),
            "demo_message": message if settings.DEMO_MESSAGES else None,
        })


class PasswordResetConfirmView(RegistrationView):
    """Set a new password with uid and token from the emailed link. Ends all sessions."""

    throttle_scope = "password_reset_confirm"

    @extend_schema(request=PasswordResetConfirmSerializer, responses={200: detail_response})
    def post(self, request):
        with transaction.atomic():  # keeps the user locked, so a link cannot be used twice
            serializer = PasswordResetConfirmSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            data = serializer.validated_data
            services.set_password(data["user"], data["new_password"], reset=True)
        return Response({"detail": _("Your password has been changed. Please log in.")})


class TwoFactorView(ServiceErrorMixin, APIView):
    """Base for turning two-factor login on and off."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = "two_factor"  # limits guessing passwords and codes with a stolen token

    def validated(self, serializer_class):
        serializer = serializer_class(data=self.request.data, context={"request": self.request})
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data


recovery_codes_response = inline_serializer(
    "RecoveryCodes", fields={"recovery_codes": serializers.ListField(child=serializers.CharField())}
)


class TwoFactorStatusView(TwoFactorView):
    throttle_classes = []

    @extend_schema(responses=inline_serializer("TwoFactorStatus", fields={
        "enabled": serializers.BooleanField(), "recovery_codes_left": serializers.IntegerField(),
    }))
    def get(self, request):
        two_factor = services.two_factor_of(request.user)
        return Response({
            "enabled": two_factor is not None,
            "recovery_codes_left": len(two_factor.recovery_codes) if two_factor else 0,
        })


class TwoFactorSetupView(TwoFactorView):
    @extend_schema(
        request=PasswordRequiredSerializer,
        responses=inline_serializer("TwoFactorSetup", fields={
            "secret": serializers.CharField(), "url": serializers.CharField(),
            "qr_code": serializers.CharField(),
        }),
    )
    def post(self, request):
        """Step 1: get a secret for the authenticator app."""
        self.validated(PasswordRequiredSerializer)
        return Response(services.set_up_two_factor(request.user))


class TwoFactorEnableView(TwoFactorView):
    @extend_schema(request=CodeSerializer, responses=recovery_codes_response)
    def post(self, request):
        """Step 2: confirm with a code from the app. The recovery codes are shown only here."""
        code = self.validated(CodeSerializer)["code"]
        return Response({"recovery_codes": services.enable_two_factor(request.user, code)})


class TwoFactorDisableView(TwoFactorView):
    @extend_schema(request=PasswordAndCodeSerializer, responses={204: None})
    def post(self, request):
        services.disable_two_factor(request.user, self.validated(PasswordAndCodeSerializer)["code"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class RecoveryCodesView(TwoFactorView):
    @extend_schema(request=PasswordAndCodeSerializer, responses=recovery_codes_response)
    def post(self, request):
        """New recovery codes. The old ones stop working."""
        code = self.validated(PasswordAndCodeSerializer)["code"]
        return Response({"recovery_codes": services.renew_recovery_codes(request.user, code)})


class ActivityView(AuditListView):
    """Logins and security changes of the current user, newest first."""

    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return account_activity(self.request.user)


class ExportAccountView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = "data_export"

    @extend_schema(request=None, responses=OpenApiTypes.OBJECT)
    def post(self, request):
        """Everything stored about the current user, as JSON."""
        return Response(services.export_account(request.user))


class DeleteAccountView(APIView):
    """
    Permanently delete the current user's account. Requires the password.

    POST rather than DELETE /me/, because a request body on DELETE is dropped
    by some proxies and left out of the OpenAPI schema.
    """

    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = "account_deletion"  # limits password guessing with a stolen token

    @extend_schema(request=DeleteAccountSerializer, responses={204: None})
    def post(self, request):
        if request.user.is_staff or request.user.is_superuser:
            raise PermissionDenied(_("Staff accounts can only be removed by an administrator."))
        serializer = DeleteAccountSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        services.delete_account(request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)
