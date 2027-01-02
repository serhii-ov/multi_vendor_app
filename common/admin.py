"""Blocking a person and blocking a business work the same in the admin site."""

from django import forms
from django.utils.translation import gettext_lazy as _


class BlockForm(forms.ModelForm):
    """Adds the two fields to the form of something with `is_active`."""

    decision = forms.ChoiceField(
        required=False, choices=[("", "---------"), ("block", _("Block")), ("open", _("Open again"))])
    reason = forms.CharField(
        required=False, max_length=500, widget=forms.Textarea(attrs={"rows": 3}),
        help_text=_("Why you block. We email it to the person, so do not name who complained."),
    )

    def why_not_open(self) -> str:
        """Why it cannot be opened again, if so."""
        return ""

    def clean(self):
        data = super().clean()
        decision = self.cleaned_data.get("decision")
        if decision == "block" and not self.cleaned_data.get("reason"):
            self.add_error("reason", _("Give a reason."))
        if decision == "block" and not self.instance.is_active:
            self.add_error("decision", _("This is already closed."))
        if decision == "open":
            problem = _("This is already open.") if self.instance.is_active else self.why_not_open()
            if problem:
                self.add_error("decision", problem)
        return data
