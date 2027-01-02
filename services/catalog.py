"""The services of all businesses, for visitors who look for one. Like public.py, it lists every field."""

from django.core.exceptions import ValidationError
from django.db.models import Count, Exists, OuterRef, Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from categories.models import Category
from vendors.models import Vendor, WorkingHours

from .models import Service
from .public import PublicAPIView, bookable_members


def bookable_services():
    """Visible ones of open businesses, if someone with working hours provides them."""
    providers = bookable_members().filter(
        Exists(WorkingHours.objects.filter(member=OuterRef("pk"))), services=OuterRef("pk"))
    return Service.objects.filter(Exists(providers), is_hidden=False, vendor__is_active=True)


class CatalogVendorSerializer(serializers.ModelSerializer):
    is_verified = serializers.BooleanField(read_only=True)

    class Meta:
        model = Vendor
        fields = ["id", "name", "address", "currency", "is_verified"]
        read_only_fields = fields


class CatalogServiceSerializer(serializers.ModelSerializer):
    category = serializers.CharField(source="category.name", read_only=True, default=None, allow_null=True)
    vendor = CatalogVendorSerializer(read_only=True)

    class Meta:
        model = Service
        fields = ["id", "name", "category", "duration_minutes", "price", "vendor"]
        read_only_fields = fields


class CatalogSubcategorySerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    service_count = serializers.IntegerField()


class CatalogCategorySerializer(CatalogSubcategorySerializer):
    service_count = serializers.IntegerField(help_text="With those of its subcategories.")
    subcategories = CatalogSubcategorySerializer(many=True)


class CatalogPagination(PageNumberPagination):
    page_size = 20


class CatalogView(PublicAPIView):
    @extend_schema(
        parameters=[OpenApiParameter("category", str, description="Id of a category, with its subcategories.")],
        responses=CatalogServiceSerializer(many=True),
    )
    def get(self, request):
        """Services that can be booked, of all businesses. Paginated with ?page=."""
        found = bookable_services().select_related("category", "vendor__verification").order_by(
            "name", "vendor__name", "pk")
        if category_id := request.query_params.get("category"):
            try:
                category = get_object_or_404(Category, pk=category_id)
            except ValidationError:  # not an id
                raise Http404 from None
            found = found.filter(Q(category=category) | Q(category__parent=category))
        paginator = CatalogPagination()
        page = paginator.paginate_queryset(found, request, self)
        return paginator.get_paginated_response(CatalogServiceSerializer(page, many=True).data)


class CatalogCategoriesView(PublicAPIView):
    @extend_schema(responses=CatalogCategorySerializer(many=True))
    def get(self, request):
        """The categories in which something can be booked."""
        counts = dict(
            bookable_services().exclude(category=None).order_by().values_list("category").annotate(Count("pk")))
        mains = {c.pk: {"id": c.pk, "name": c.name, "service_count": counts.get(c.pk, 0), "subcategories": []}
                 for c in Category.objects.filter(parent=None)}
        for sub in Category.objects.filter(pk__in=counts).exclude(parent=None):
            main = mains[sub.parent_id]
            main["service_count"] += counts[sub.pk]
            main["subcategories"].append({"id": sub.pk, "name": sub.name, "service_count": counts[sub.pk]})
        used = [main for main in mains.values() if main["service_count"]]
        return Response(CatalogCategorySerializer(used, many=True).data)
