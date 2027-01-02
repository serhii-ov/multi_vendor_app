from django import forms
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.forms import BaseInlineFormSet
from django.utils.translation import gettext_lazy as _

from common.admin import BlockForm

from . import services
from .models import (
    StaffInvitation, TimeOff, Vendor, VendorMember, VendorVerification, WorkingHours, has_overlap,
)
from .signals import timezone_changing


class VendorMemberInline(admin.TabularInline):
    """People can be added, for a business without an owner. The team does everything else."""

    model = VendorMember
    extra = 0
    autocomplete_fields = ["user"]

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class VendorForm(BlockForm):
    def clean(self):
        data = super().clean()
        new_zone = self.cleaned_data.get("timezone")
        if self.instance.pk and new_zone and "timezone" in self.changed_data:
            try:
                # The admin saves in a transaction, so nobody can book until it is saved.
                vendor = Vendor.objects.select_for_update().get(pk=self.instance.pk)
                timezone_changing.send(sender=Vendor, vendor=vendor, timezone=new_zone)
            except services.VendorError as exc:
                self.add_error("timezone", exc.message)
            except Vendor.DoesNotExist:
                pass  # a new business, which has its id already
        return data

    def why_not_open(self):
        owner = services.owner_of(self.instance)
        if owner is None:
            return _("It has no owner. Add one to the team first.")
        return "" if owner.is_active else _("Its owner is blocked. Open the account of the owner first.")


@admin.register(Vendor)
class VendorAdmin(admin.ModelAdmin):
    form = VendorForm
    list_display = ["name", "email", "phone_number", "timezone", "is_active", "blocked_at", "created_at"]
    list_filter = ["is_active", ("blocked_at", admin.EmptyFieldListFilter)]
    search_fields = [
        "name", "email", "phone_number", "memberships__user__email",
        "memberships__user__first_name", "memberships__user__last_name",
    ]
    readonly_fields = ["is_active", "blocked_at", "block_reason", "created_at", "updated_at"]
    about = ["name", "description", "email", "phone_number", "address", "timezone", "currency"]
    inlines = [VendorMemberInline]

    def get_fieldsets(self, request, obj=None):
        sets = [(None, {"fields": self.about})]
        if obj:
            decide = ["decision", "reason"] if self.has_change_permission(request, obj) else []
            sets.append((_("Blocking"), {"fields": [*self.readonly_fields, *decide]}))
        return sets

    def save_model(self, request, obj, form, change):
        if change:
            services.update_vendor(obj, {})  # the form has already set the new values
            if form.cleaned_data["decision"] == "block":
                services.block_vendor(obj, form.cleaned_data["reason"])
            elif form.cleaned_data["decision"] == "open":
                services.unblock_vendor(obj)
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
    """
    The rules about owners and booked people are in the services, which the team uses. So
    here only the job title and the work time can be changed.
    """

    list_display = ["user", "vendor", "role", "job_title", "suspended_at", "created_at"]
    list_filter = ["role"]
    list_select_related = ["user", "vendor"]
    search_fields = ["user__email", "vendor__name"]
    autocomplete_fields = ["user", "vendor"]
    inlines = [WorkingHoursInline, TimeOffInline]

    def get_readonly_fields(self, request, obj=None):
        return ["user", "vendor", "role", "suspended_at"] if obj else []

    def save_related(self, request, form, formsets, change):
        before = services.work_time_of(form.instance)
        super().save_related(request, form, formsets, change)
        services.report_work_time(before, by_platform=True)

    def has_delete_permission(self, request, obj=None):
        return False  # so a person or a business with a team cannot be deleted either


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
