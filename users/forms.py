from django import forms
from django.contrib.admin.forms import AdminAuthenticationForm
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _
from rest_framework.throttling import BaseThrottle

from audit.services import Action, record

from . import services


class AvatarField(forms.ImageField):
    """Photos uploaded in the admin site get the same checks and processing as in the API."""

    def to_python(self, data):
        # Skips ImageField.to_python(), which decodes any format.
        file = forms.FileField.to_python(self, data)
        return services.process_avatar(file) if file else None

    def widget_attrs(self, widget):
        return {**super().widget_attrs(widget), "accept": "image/jpeg,image/png,image/webp"}


class LimitedAdminLoginForm(AdminAuthenticationForm):
    """The admin login page, with the same login limit and two-factor codes as the API."""

    code = forms.CharField(
        label=_("Two-factor code (if turned on)"), required=False, max_length=32,
        widget=forms.TextInput(attrs={"autocomplete": "one-time-code"}),
    )

    def clean(self):
        email = self.cleaned_data.get("username")
        if not email or not self.cleaned_data.get("password"):
            return super().clean()
        try:
            attempt = services.start_login(email, BaseThrottle().get_ident(self.request))
            data = super().clean()  # raises if the login fails
            services.check_second_factor(attempt, self.user_cache, self.cleaned_data.get("code", ""))
        except services.RegistrationError as exc:
            raise ValidationError(exc.message, code=exc.code)
        services.login_succeeded(attempt)
        record(Action.LOGIN, actor=self.user_cache, site="admin")
        return data
