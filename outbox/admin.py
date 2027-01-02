from django.contrib import admin

from .models import QueuedEmail


@admin.register(QueuedEmail)
class QueuedEmailAdmin(admin.ModelAdmin):
    """
    Should be almost empty. If it grows, send_emails is not running or the mail server fails.
    The text is not shown: it may contain links that open an account.
    """

    list_display = ["subject", "to", "urgent", "created_at", "attempts", "next_attempt_at", "last_error"]
    exclude = ["body", "html", "calendar"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
