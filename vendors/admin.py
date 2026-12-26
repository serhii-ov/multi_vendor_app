from django import forms
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.forms import BaseInlineFormSet
from django.utils.translation import gettext_lazy as _

from . import services
from .models import (
    StaffInvitation, TimeOff, Vendor, VendorMember, VendorVerification, WorkingHours, has_overlap,
)


class VendorMemberInline(admin.TabularInline):
    model = VendorMember
    extra = 0
    autocomplete_fields = ["user"]


@admin.register(Vendor)
class VendorAdmin(admin.ModelAdmin):
    list_display = ["name", "email", "phone_number", "timezone", "is_active", "created_at"]
    list_filter = ["is_active"]
    search_fields = ["name", "email", "phone_number"]
    readonly_fields = ["created_at", "updated_at"]
    inlines = [VendorMemberInline]

    def save_model(self, request, obj, form, change):
        if change:
            services.update_vendor(obj, {})  # the form has already set the new values
        else:
            super().save_model(request, obj, form, change)


class WorkingHoursFormSet(BaseInlineFormSet):
    """Checks the submitted week as a whole, so rows can be moved or deleted together."""

    def clean(self):
        super().clean()
        if any(self.errors):
            return
        rows = [
            form.cleaned_data for form in self.forms
            if form.cleaned_data and form not in self.deleted_forms
        ]
        intervals = [(r["weekday"], r["start_time"], r["end_time"]) for r in rows]
        if has_overlap(intervals):
            raise ValidationError(_("Intervals on the same day must not overlap."))
        member = self.instance
        if member.user_id and member.vendor_id:  # else the member form shows its own errors
            vendor = services.find_conflicting_vendor(member, intervals)
            if vendor:
                raise ValidationError(services.conflict_message(vendor))


class WorkingHoursInline(admin.TabularInline):
    model = WorkingHours
    formset = WorkingHoursFormSet
    extra = 0


class TimeOffInline(admin.TabularInline):
    model = TimeOff
    extra = 0


@admin.register(VendorMember)
class VendorMemberAdmin(admin.ModelAdmin):
    list_display = ["user", "vendor", "role", "job_title", "suspended_at", "created_at"]
    list_filter = ["role"]
    list_select_related = ["user", "vendor"]
    search_fields = ["user__email", "vendor__name"]
    autocomplete_fields = ["user", "vendor"]
    inlines = [WorkingHoursInline, TimeOffInline]


@admin.register(StaffInvitation)
class StaffInvitationAdmin(admin.ModelAdmin):
    list_display = ["email", "vendor", "job_title", "created_at"]
    list_select_related = ["vendor"]
    search_fields = ["email", "vendor__name"]
    autocomplete_fields = ["vendor"]


class ReviewForm(forms.ModelForm):
    decision = forms.ChoiceField(
        choices=[("", "---------"), ("approve", _("Approve")), ("reject", _("Reject"))]
    )
    seen = forms.CharField(widget=forms.HiddenInput)

    class Meta:
        model = VendorVerification
        fields = ["review_note"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["seen"].initial = self.instance.submitted_at.isoformat()

    def clean(self):
        data = super().clean()
        # The admin saves in a transaction, so the row stays locked until the decision is saved.
        current = VendorVerification.objects.select_for_update().get(pk=self.instance.pk)
        if data.get("seen") != current.submitted_at.isoformat():
            raise ValidationError(_("The owner has changed the details. Reload the page and check them again."))
        if data.get("decision") == "reject" and not data.get("review_note"):
            self.add_error("review_note", _("Give the owner a reason."))
        return data


@admin.register(VendorVerification)
class VendorVerificationAdmin(admin.ModelAdmin):
    """Where companies are checked. Filter by "Pending" to see what is waiting."""

    form = ReviewForm
    list_display = ["legal_name", "country", "registration_number", "vendor", "status", "submitted_at"]
    list_filter = ["status", "country"]
    list_select_related = ["vendor"]
    search_fields = ["legal_name", "registration_number", "vendor__name"]
    readonly_fields = [
        "vendor", "legal_name", "country", "registration_number", "tax_number", "address",
        "other_businesses", "status", "submitted_at", "reviewed_at", "reviewed_by",
    ]
    fields = [*readonly_fields, "decision", "review_note", "seen"]

    @admin.display(description=_("Other businesses with this registration number"))
    def other_businesses(self, obj):
        return ", ".join(
            f"{v.vendor.name} ({v.get_status_display()})" for v in services.same_company(obj)
        ) or "-"

    def has_add_permission(self, request):
        return False

    def save_model(self, request, obj, form, change):
        services.review_company(
            obj, form.cleaned_data["decision"] == "approve", obj.review_note, request.user
        )
