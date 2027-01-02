from django.contrib import admin

from .models import Service


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    """To look at when helping a business. Its owner and admins make the changes."""

    list_display = ["name", "vendor", "category", "duration_minutes", "price", "is_hidden", "created_at"]
    list_filter = ["is_hidden", ("category", admin.RelatedOnlyFieldListFilter)]
    list_select_related = ["vendor", "category__parent"]
    search_fields = ["name", "vendor__name"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
