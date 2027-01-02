from django.contrib import admin

from .models import Category


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    """One that services use cannot be deleted. Rename it, or ask the businesses to change them."""

    list_display = ["name", "parent"]
    list_filter = [("parent", admin.RelatedOnlyFieldListFilter)]
    list_select_related = ["parent"]
    ordering = ["parent__name", "name"]
    search_fields = ["name", "parent__name"]
