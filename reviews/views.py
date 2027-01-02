from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from services.public import PublicAPIView
from vendors.models import Vendor
from vendors.views.base import TeamAPIView, VendorAPIView

from . import services
from .models import Review
from .serializers import (
    AnswerSerializer, MyReviewSerializer, MyReviewsSerializer, PublicReviewSerializer, ReportSerializer,
    VendorReviewSerializer, WriteReviewSerializer,
)


class ReviewPagination(PageNumberPagination):
    page_size = 10


def _page(request, view, vendor: Vendor, serializer) -> Response:
    paginator = ReviewPagination()
    page = paginator.paginate_queryset(services.published_reviews(vendor), request, view)
    response = paginator.get_paginated_response(serializer(page, many=True).data)
    response.data["average"] = services.average_rating(vendor)
    return response


class PublicReviewListView(PublicAPIView):
    @extend_schema(responses=PublicReviewSerializer(many=True))
    def get(self, request, vendor_id):
        """Of an open business, the latest first, and the `average` of all. Paginated with ?page=."""
        vendor = get_object_or_404(Vendor, pk=vendor_id, is_active=True)
        return _page(request, self, vendor, PublicReviewSerializer)


class MyReviewListView(VendorAPIView):
    @extend_schema(responses=MyReviewsSerializer)
    def get(self, request):
        """All reviews the current user has written, and the bookings they can review."""
        return Response(MyReviewsSerializer({
            "reviews": services.reviews_by(request.user),
            "open": services.reviewable_bookings(request.user).values_list("pk", flat=True),
        }).data)


class MyReviewView(VendorAPIView):
    throttle_scope = "review"

    def get_throttles(self):
        return super().get_throttles() if self.request.method == "PUT" else []

    @extend_schema(request=WriteReviewSerializer, responses=MyReviewSerializer)
    def put(self, request, booking_id):
        """Write or change the review of a booking, until 30 days after it."""
        booking = get_object_or_404(request.user.bookings, pk=booking_id)
        data = self.validated(WriteReviewSerializer).validated_data
        review = services.save_review(request.user, booking, data["rating"], data.get("text", ""))
        return Response(MyReviewSerializer(review).data)

    @extend_schema(responses={204: None})
    def delete(self, request, booking_id):
        """At any time."""
        review = get_object_or_404(services.reviews_by(request.user), booking=booking_id)
        services.delete_review(review)
        return Response(status=status.HTTP_204_NO_CONTENT)


class VendorReviewListView(TeamAPIView):
    @extend_schema(responses=VendorReviewSerializer(many=True))
    def get(self, request, vendor_id):
        """Owner and admins. Like the public list, with the booking of each review."""
        self.require_manager()
        return _page(request, self, self.vendor, VendorReviewSerializer)


class VendorReviewAPIView(TeamAPIView):
    def get_review(self, review_id) -> Review:
        self.require_manager()
        return get_object_or_404(services.published_reviews(self.vendor), pk=review_id)


class AnswerReviewView(VendorReviewAPIView):
    @extend_schema(request=AnswerSerializer, responses=VendorReviewSerializer)
    def post(self, request, vendor_id, review_id):
        """Owner and admins, once, and again if the customer changes the review. Everyone can read it."""
        review = self.get_review(review_id)
        data = self.validated(AnswerSerializer).validated_data
        review = services.answer_review(review, data["answer"], data["version"], request.user)
        return Response(VendorReviewSerializer(review).data)


class ReportReviewView(VendorReviewAPIView):
    @extend_schema(request=ReportSerializer, responses=VendorReviewSerializer)
    def post(self, request, vendor_id, review_id):
        """Owner and admins: ask the administrators to check a review that breaks the rules."""
        review = self.get_review(review_id)
        reason = self.validated(ReportSerializer).validated_data["reason"]
        return Response(VendorReviewSerializer(services.report_review(review, reason, request.user)).data)
