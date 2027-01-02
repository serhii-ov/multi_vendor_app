from django.contrib import admin
from django.contrib.auth.admin import GroupAdmin, UserAdmin as BaseUserAdmin
from django.contrib.auth.forms import UserChangeForm
from django.contrib.auth.models import Group
from django.db import models
from django.utils.translation import gettext_lazy as _

from common.admin import BlockForm

from .forms import AvatarField, LimitedAdminLoginForm
from .models import CustomUser, PendingRegistration, TwoFactor
from .services import DELETED, block_user, unblock_user

admin.site.unregister(Group)


@admin.register(Group)
class SuperuserGroupAdmin(GroupAdmin):
    """Groups give rights, so only superusers see them: others could give themselves more."""

    def has_module_permission(self, request):
        return request.user.is_superuser

    has_view_permission = has_add_permission = has_change_permission = has_delete_permission = (
        lambda self, request, obj=None: request.user.is_superuser)


class UserForm(UserChangeForm, BlockForm):
    def why_not_open(self):
        return _("This account was deleted.") if self.instance.email.endswith(DELETED) else ""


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

    def has_delete_permission(self, request, obj=None):
        return super().has_delete_permission(request, obj) and (
            request.user.is_superuser or obj is None or not obj.user.is_staff)


@admin.register(CustomUser)
class UserAdmin(BaseUserAdmin):
    ordering = ["-created_at"]
    form = UserForm
    formfield_overrides = {models.ImageField: {"form_class": AvatarField}}

    def save_model(self, request, obj, form, change):
        if not change:
            return super().save_model(request, obj, form, change)
        # Only what was edited, see UserSerializer.update()
        fields = {field.name for field in obj._meta.concrete_fields}
        obj.save(update_fields=[*(fields & set(form.changed_data)), "updated_at"])
        if form.cleaned_data.get("decision") == "block":
            block_user(obj, form.cleaned_data["reason"])
        elif form.cleaned_data.get("decision") == "open":
            unblock_user(obj)

    def has_change_permission(self, request, obj=None):
        """Or a helper could take over the account of an administrator, or get more rights."""
        return super().has_change_permission(request, obj) and (
            request.user.is_superuser or obj is None or not (obj.is_staff or obj.is_superuser))

    def has_delete_permission(self, request, obj=None):
        return super().has_delete_permission(request, obj) and (
            request.user.is_superuser or obj is None or not (obj.is_staff or obj.is_superuser))

    def get_readonly_fields(self, request, obj=None):
        rights = [] if request.user.is_superuser else ["is_staff", "is_superuser", "groups", "user_permissions"]
        return [*self.readonly_fields, *rights]

    def get_fieldsets(self, request, obj=None):
        sets = super().get_fieldsets(request, obj)
        # Not your own: nobody might be left to open it again
        if obj and obj != request.user and self.has_change_permission(request, obj):
            sets = [*sets, (_("Blocking"), {"fields": ("decision", "reason")})]
        return sets
    list_display = [
        "email", "first_name", "last_name", "phone_number",
        "is_email_verified", "is_phone_verified", "is_active", "is_staff", "created_at",
    ]
    list_filter = ["is_active", "is_staff", "is_email_verified", "is_phone_verified"]
    search_fields = ["email", "first_name", "last_name", "phone_number"]
    readonly_fields = [
        "is_active", "block_reason", "created_at", "updated_at", "last_login", "terms_accepted_at", "terms_version",
    ]
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        (_("Personal info"), {"fields": ("first_name", "last_name", "phone_number", "avatar")}),
        (_("Preferences"), {"fields": ("timezone", "language", "wants_review_emails")}),
        (_("Verification"), {"fields": (
            "is_email_verified", "is_phone_verified", "terms_accepted_at", "terms_version",
        )}),
        (_("Permissions"), {"fields": (
            "is_active", "block_reason", "is_staff", "is_superuser", "groups", "user_permissions",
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
