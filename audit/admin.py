from django.contrib import admin

from .models import AuditEvent


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    """Read only."""

    list_display = ["created_at", "action", "actor", "target", "vendor"]
    list_filter = ["action"]
    list_select_related = ["actor", "target", "vendor"]
    search_fields = ["actor__email", "target__email", "vendor__name"]
    date_hierarchy = "created_at"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
