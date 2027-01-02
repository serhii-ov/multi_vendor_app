from drf_spectacular.utils import extend_schema
from rest_framework import permissions, serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Category


class SubcategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ["id", "name"]
        read_only_fields = fields


class CategorySerializer(serializers.ModelSerializer):
    subcategories = SubcategorySerializer(many=True, read_only=True)

    class Meta:
        model = Category
        fields = ["id", "name", "subcategories"]
        read_only_fields = fields


class CategoryListView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    @extend_schema(responses=CategorySerializer(many=True))
    def get(self, request):
        """The main categories with their subcategories. A service can be in either."""
        categories = Category.objects.filter(parent=None).prefetch_related("subcategories")
        return Response(CategorySerializer(categories, many=True).data)
