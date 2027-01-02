from django.db import models
from django.utils.translation import gettext_lazy as _


class QueuedEmail(models.Model):
    """Waits for the command send_emails, which deletes it once it is sent. See services.py."""

    to = models.EmailField()
    subject = models.CharField(max_length=300)
    body = models.TextField()
    html = models.TextField(blank=True, default="", help_text=_("The same text with a layout, if any."))
    calendar = models.TextField(blank=True, default="", help_text=_("The content of an attached .ics file."))
    urgent = models.BooleanField(default=False, help_text=_("Somebody is waiting for it, so it goes first."))
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField()
    last_error = models.CharField(max_length=500, blank=True, default="")

    class Meta:
        ordering = ["pk"]
        indexes = [models.Index(fields=["to"])]

    def __str__(self):
        return self.subject
