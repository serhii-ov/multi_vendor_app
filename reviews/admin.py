from django import forms
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from . import services
from .models import Review


class DecisionForm(forms.ModelForm):
    decision = forms.ChoiceField(choices=[
        ("", "---------"), ("publish", _("Publish, or leave published")), ("remove", _("Remove the review")),
        ("remove_answer", _("Remove only the answer of the business")),
    ])
    seen = forms.CharField(widget=forms.HiddenInput)

    class Meta:
        model = Review
        fields = ["note"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["seen"].initial = self.instance.version
        self.fields["note"].help_text = _("The reason of a removal. We email it to who wrote the text.")

    def clean(self):
        data = super().clean()
        # The admin saves in a transaction, so the row stays locked until the decision is saved.
        current = Review.objects.select_for_update().filter(pk=self.instance.pk).first()
        if current is None or current.rating is None or data.get("seen") != current.version:
            raise ValidationError(_("The customer has changed or deleted the review. Reload the page."))
        if data.get("decision") in ("remove", "remove_answer") and not data.get("note"):
            self.add_error("note", _("Give a reason."))
        if data.get("decision") == "remove_answer" and not current.answer:
            self.add_error("decision", _("There is no answer."))
        return data


class NeedsCheckFilter(admin.SimpleListFilter):
    title = _("needs a decision")
    parameter_name = "check"

    def lookups(self, request, model_admin):
        return [("yes", _("Yes"))]

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.filter(
                Q(status=Review.Status.PENDING) | Q(reported_at__isnull=False, checked_at=None))
        return queryset


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    """Where abuse is removed. Filter by "needs a decision" to see what is waiting."""

    form = DecisionForm
    list_display = ["vendor", "rating", "status", "reported_at", "checked_at", "created_at"]
    list_filter = [NeedsCheckFilter, "status", "rating"]
    list_select_related = ["vendor"]
    search_fields = ["vendor__name", "text", "booking__customer__email"]
    readonly_fields = [
        "vendor", "booking", "booking_status", "customer", "rating", "text", "status", "created_at", "edited_at",
        "answer", "answered_at", "reported_at", "report_reason", "checked_at",
    ]
    fields = [*readonly_fields, "decision", "note", "seen"]

    @admin.display(description=_("The business says"))
    def booking_status(self, obj):
        return obj.booking.get_status_display()

    @admin.display(description=_("Customer"))
    def customer(self, obj):
        return obj.booking.customer

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False  # a removed review stays, or the customer could write it again

    def save_model(self, request, obj, form, change):
        note = form.cleaned_data["note"]
        if form.cleaned_data["decision"] == "remove_answer":
            services.remove_answer(obj, note)
        else:
            services.check_review(obj, form.cleaned_data["decision"] == "publish", note)
