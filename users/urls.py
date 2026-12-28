from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from . import views

app_name = "users"

urlpatterns = [
    path("register/", views.RegisterView.as_view(), name="register"),
    path("register/resend-code/", views.ResendPhoneCodeView.as_view(), name="register-resend-code"),
    path("register/verify-phone/", views.VerifyPhoneView.as_view(), name="register-verify-phone"),
    path("register/resend-email/", views.ResendConfirmationEmailView.as_view(), name="register-resend-email"),
    path("register/confirm-email/", views.ConfirmEmailView.as_view(), name="register-confirm-email"),
    path("register/<uuid:registration_id>/", views.RegistrationStatusView.as_view(), name="register-status"),
    path("token/", views.LoginView.as_view(), name="token-obtain"),
    path("token/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
    path("logout-all/", views.LogoutAllView.as_view(), name="logout-all"),
    path("password/change/", views.ChangePasswordView.as_view(), name="password-change"),
    path("password/reset/", views.PasswordResetView.as_view(), name="password-reset"),
    path("password/reset/confirm/", views.PasswordResetConfirmView.as_view(), name="password-reset-confirm"),
    path("two-factor/", views.TwoFactorStatusView.as_view(), name="two-factor"),
    path("two-factor/setup/", views.TwoFactorSetupView.as_view(), name="two-factor-setup"),
    path("two-factor/enable/", views.TwoFactorEnableView.as_view(), name="two-factor-enable"),
    path("two-factor/disable/", views.TwoFactorDisableView.as_view(), name="two-factor-disable"),
    path("two-factor/recovery-codes/", views.RecoveryCodesView.as_view(), name="two-factor-recovery-codes"),
    path("me/activity/", views.ActivityView.as_view(), name="me-activity"),
    path("me/export/", views.ExportAccountView.as_view(), name="me-export"),
    path("me/", views.MeView.as_view(), name="me"),
    path("me/email/", views.ChangeEmailView.as_view(), name="me-email"),
    path("me/email/confirm/", views.ConfirmNewEmailView.as_view(), name="me-email-confirm"),
    path("me/phone/", views.ChangePhoneView.as_view(), name="me-phone"),
    path("me/phone/confirm/", views.ConfirmNewPhoneView.as_view(), name="me-phone-confirm"),
    path("me/delete/", views.DeleteAccountView.as_view(), name="me-delete"),
]
