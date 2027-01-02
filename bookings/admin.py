from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from .models import Booking


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    """To look at when there is a problem. The customer and the business make the changes."""

    list_display = ["service_name", "vendor", "starts_at", "customer", "guest_name", "provider", "status"]
    list_filter = ["status"]
    list_select_related = ["vendor", "customer", "provider"]
    search_fields = [
        "id", "vendor__name", "service_name", "guest_name", "guest_phone",
        "customer__email", "customer__first_name", "customer__last_name", "customer__phone_number",
        "provider__email", "provider__first_name", "provider__last_name",
    ]
    readonly_fields = ["contact"]
    date_hierarchy = "starts_at"

    @admin.display(description=_("Contact of the customer"))
    def contact(self, obj):
        customer = obj.customer
        if customer is None:
            return f"{obj.guest_name} {obj.guest_phone}"
        return f"{customer.get_full_name()}, {customer.email}, {customer.phone_number or '-'}"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
