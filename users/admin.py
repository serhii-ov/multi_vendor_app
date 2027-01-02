from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.db import models
from django.utils.translation import gettext_lazy as _

from .forms import AvatarField, LimitedAdminLoginForm
from .models import CustomUser, PendingRegistration, TwoFactor

admin.site.login_form = LimitedAdminLoginForm
admin.site.login_template = "users/admin_login.html"


@admin.register(TwoFactor)
class TwoFactorAdmin(admin.ModelAdmin):
    """Only to help someone who lost both the phone and the recovery codes: delete the row."""

    list_display = ["user", "confirmed_at"]
    search_fields = ["user__email"]
    fields = readonly_fields = ["user", "confirmed_at"]  # never show the secret

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(CustomUser)
class UserAdmin(BaseUserAdmin):
    ordering = ["-created_at"]
    formfield_overrides = {models.ImageField: {"form_class": AvatarField}}

    def save_model(self, request, obj, form, change):
        if not change:
            return super().save_model(request, obj, form, change)
        # Only what was edited, see UserSerializer.update()
        fields = {field.name for field in obj._meta.concrete_fields}
        obj.save(update_fields=[*(fields & set(form.changed_data)), "updated_at"])
    list_display = [
        "email", "first_name", "last_name", "phone_number",
        "is_email_verified", "is_phone_verified", "is_active", "is_staff", "created_at",
    ]
    list_filter = ["is_active", "is_staff", "is_email_verified", "is_phone_verified"]
    search_fields = ["email", "first_name", "last_name", "phone_number"]
    readonly_fields = ["created_at", "updated_at", "last_login", "terms_accepted_at", "terms_version"]
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        (_("Personal info"), {"fields": ("first_name", "last_name", "phone_number", "avatar")}),
        (_("Preferences"), {"fields": ("timezone", "language", "wants_review_emails")}),
        (_("Verification"), {"fields": (
            "is_email_verified", "is_phone_verified", "terms_accepted_at", "terms_version",
        )}),
        (_("Permissions"), {"fields": (
            "is_active", "is_staff", "is_superuser", "groups", "user_permissions",
        )}),
        (_("Dates"), {"fields": ("last_login", "created_at", "updated_at")}),
    )
    add_fieldsets = (
        (None, {
            "classes": ("wide",),
            "fields": ("email", "first_name", "last_name", "password1", "password2"),
        }),
    )


@admin.register(PendingRegistration)
class PendingRegistrationAdmin(admin.ModelAdmin):
    list_display = ["email", "phone_number", "status", "created_at", "expires_at"]
    list_filter = ["status"]
    search_fields = ["email", "phone_number"]
    exclude = ["password", "phone_code_hash", "email_token_hash"]
    readonly_fields = [f.name for f in PendingRegistration._meta.fields
                       if f.name not in ("password", "phone_code_hash", "email_token_hash")]

    def has_add_permission(self, request):
        return False
