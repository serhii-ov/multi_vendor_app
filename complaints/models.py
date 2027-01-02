import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from vendors.models import Vendor


class Complaint(models.Model):
    """Somebody tells us that a business breaks the rules. The business does not see it."""

    class Reason(models.TextChoices):
        PRETENDING = "pretending", _("It pretends to be someone else")
        MISLEADING = "misleading", _("Wrong or misleading information")
        OFFENSIVE = "offensive", _("Offensive content")
        ILLEGAL = "illegal", _("Something illegal")
        OTHER = "other", _("Something else")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    vendor = models.ForeignKey(Vendor, on_delete=models.CASCADE, related_name="complaints")
    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="complaints",
        help_text=_("Empty: someone who was not logged in."),
    )
    email = models.EmailField(
        blank=True, default="", help_text=_("Of someone who was not logged in. Not checked: it may be wrong."))
    reason = models.CharField(max_length=20, choices=Reason.choices)
    text = models.TextField(max_length=2000)
    created_at = models.DateTimeField(default=timezone.now)
    closed_at = models.DateTimeField(null=True, blank=True)
    note = models.TextField(
        max_length=2000, blank=True, default="", help_text=_("What was done. Only administrators see it."))

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.vendor}, {self.created_at:%Y-%m-%d}"
