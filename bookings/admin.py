from django.contrib import admin

from .models import Booking, QueuedEmail


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(QueuedEmail)
class QueuedEmailAdmin(ReadOnlyAdmin):
    """Should be almost empty. If it grows, send_emails is not running or the mail server fails."""

    list_display = ["subject", "to", "created_at", "attempts", "next_attempt_at", "last_error"]
    exclude = ["body"]


@admin.register(Booking)
class BookingAdmin(ReadOnlyAdmin):
    """To look at when there is a problem. The customer and the business make the changes."""

    list_display = ["service_name", "vendor", "starts_at", "customer", "guest_name", "provider", "status"]
    list_filter = ["status"]
    list_select_related = ["vendor", "customer", "provider"]
    search_fields = ["vendor__name", "customer__email", "guest_name", "provider__email", "service_name"]
    date_hierarchy = "starts_at"
