from django import forms
from django.contrib import admin
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from .models import Complaint


class ComplaintForm(forms.ModelForm):
    is_closed = forms.BooleanField(required=False, label=_("Dealt with"))

    class Meta:
        model = Complaint
        fields = ["note"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["is_closed"].initial = self.instance.closed_at is not None


class OpenFilter(admin.SimpleListFilter):
    title = _("needs a decision")
    parameter_name = "check"

    def lookups(self, request, model_admin):
        return [("yes", _("Yes"))]

    def queryset(self, request, queryset):
        return queryset.filter(closed_at=None) if self.value() == "yes" else queryset


@admin.register(Complaint)
class ComplaintAdmin(admin.ModelAdmin):
    """Nobody is told automatically: write to the person yourself. Block a business on its own page."""

    form = ComplaintForm
    list_display = ["vendor", "reason", "created_at", "closed_at"]
    list_filter = [OpenFilter, "reason"]
    list_select_related = ["vendor"]
    search_fields = ["vendor__name", "text", "email", "reporter__email"]
    readonly_fields = ["business", "all_complaints", "reason", "text", "reporter", "email", "created_at", "closed_at"]
    fields = [*readonly_fields, "note", "is_closed"]

    @admin.display(description=_("Business"))
    def business(self, obj):
        return format_html(
            '<a href="{}">{}</a>', reverse("admin:vendors_vendor_change", args=[obj.vendor_id]), obj.vendor)

    @admin.display(description=_("Complaints about this business in total"))
    def all_complaints(self, obj):
        return obj.vendor.complaints.count()

    def has_add_permission(self, request):
        return False

    def save_model(self, request, obj, form, change):
        if not form.cleaned_data["is_closed"]:
            obj.closed_at = None
        elif obj.closed_at is None:
            obj.closed_at = timezone.now()
        super().save_model(request, obj, form, change)
