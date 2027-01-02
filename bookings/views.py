"""Free times for everyone, the bookings of a customer and those of a business."""

from datetime import timedelta

from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from services.models import Service
from services.public import PublicAPIView
from vendors.views.base import TeamAPIView, VendorAPIView

from . import services
from .free_times import CUSTOMER_NOTICE, MAX_DAYS_AHEAD, NO_NOTICE, free_times, next_free_day, today_in
from .models import Booking
from .serializers import (
    CreateBookingSerializer, EnterBookingSerializer, MoveSerializer, MyBookingSerializer, StatusSerializer,
    VendorBookingSerializer, WhenSerializer,
)


class DayQuerySerializer(serializers.Serializer):
    date = serializers.DateField(help_text="A day in the time zone of the business.")


class BookedDayQuerySerializer(DayQuerySerializer):
    provider_id = serializers.UUIDField(required=False, help_text="Id of a member. Empty: everyone.")

    def validate_date(self, value):
        if not 2000 <= value.year <= 2100:
            raise serializers.ValidationError(_("Enter a valid date."))
        return value


class FreeTimeSerializer(serializers.Serializer):
    starts_at = serializers.DateTimeField()
    provider_ids = serializers.ListField(
        child=serializers.UUIDField(), help_text="Who is free then, of those who provide the service.",
    )


class NextDayQuerySerializer(serializers.Serializer):
    after = serializers.DateField(help_text="Only days later than this one.")
    provider_id = serializers.UUIDField(required=False, help_text="Empty: anyone.")


class NextDaySerializer(serializers.Serializer):
    date = serializers.DateField(allow_null=True, help_text="null: nothing is free as far as people can book.")


def get_public_service(vendor_id, service_id) -> Service:
    return get_object_or_404(
        Service.objects.select_related("vendor"),
        pk=service_id, vendor=vendor_id, vendor__is_active=True, is_hidden=False,
    )


def _next_free_day(request, service: Service, notice: timedelta, moving: Booking | None = None) -> Response:
    query = NextDayQuerySerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    day = next_free_day(
        service, query.validated_data["after"], query.validated_data.get("provider_id"), moving, notice)
    return Response(NextDaySerializer({"date": day}).data)


def _free_times(request, service: Service, notice: timedelta, moving: Booking | None = None) -> Response:
    query = DayQuerySerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    day = query.validated_data["date"]
    if day > today_in(service.vendor.timezone) + timedelta(days=MAX_DAYS_AHEAD):
        raise serializers.ValidationError(
            {"date": _("Choose a day within the next %(days)s days.") % {"days": MAX_DAYS_AHEAD}}
        )
    return Response(FreeTimeSerializer(free_times(service, day, moving, notice), many=True).data)


class NextFreeDayView(PublicAPIView):
    @extend_schema(parameters=[NextDayQuerySerializer], responses=NextDaySerializer)
    def get(self, request, vendor_id, service_id):
        """The next day with a free time, so that people need not try one day after another."""
        return _next_free_day(request, get_public_service(vendor_id, service_id), CUSTOMER_NOTICE)


class FreeTimesView(PublicAPIView):
    @extend_schema(parameters=[DayQuerySerializer], responses=FreeTimeSerializer(many=True))
    def get(self, request, vendor_id, service_id):
        """Times on one day when the service can be booked. Does not say why others are not free."""
        return _free_times(request, get_public_service(vendor_id, service_id), CUSTOMER_NOTICE)


class BookingPagination(PageNumberPagination):
    page_size = 30


def _page(request, view, bookings):
    """One page of the bookings asked for with ?when=, and the paginator."""
    query = WhenSerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    paginator = BookingPagination()
    upcoming = query.validated_data["when"] == "upcoming"
    return paginator.paginate_queryset(services.list_bookings(bookings, upcoming), request, view), paginator


class MyBookingListView(VendorAPIView):
    throttle_scope = "booking"  # so that nobody fills the calendar of a business

    def get_throttles(self):
        return super().get_throttles() if self.request.method == "POST" else []

    @extend_schema(parameters=[WhenSerializer], responses=MyBookingSerializer(many=True))
    def get(self, request):
        """What the current user has booked. Paginated with ?page=."""
        page, paginator = _page(request, self, request.user.bookings)
        return paginator.get_paginated_response(MyBookingSerializer(page, many=True).data)

    @extend_schema(request=CreateBookingSerializer, responses={201: MyBookingSerializer})
    def post(self, request):
        """Book a free time. Answers 409 with the code "not_free" if somebody was faster."""
        data = self.validated(CreateBookingSerializer).validated_data
        service = get_object_or_404(
            Service, pk=data["service_id"], is_hidden=False, vendor__is_active=True
        )
        booking = services.create_booking(
            request.user, service, data["starts_at"], data.get("provider_id"), data["seen_price"]
        )
        return Response(MyBookingSerializer(booking).data, status=status.HTTP_201_CREATED)


class CancelMyBookingView(VendorAPIView):
    @extend_schema(request=None, responses=MyBookingSerializer)
    def post(self, request, booking_id):
        """Until it begins."""
        booking = get_object_or_404(request.user.bookings, pk=booking_id)
        return Response(MyBookingSerializer(services.cancel_by_customer(booking)).data)


def get_my_booking(request, booking_id) -> Booking:
    return get_object_or_404(
        request.user.bookings.select_related("service__vendor", "vendor", "customer"), pk=booking_id)


class MoveMyBookingView(VendorAPIView):
    throttle_scope = "booking"  # each move sends emails

    def get_throttles(self):
        return super().get_throttles() if self.request.method == "PUT" else []

    @extend_schema(parameters=[DayQuerySerializer], responses=FreeTimeSerializer(many=True))
    def get(self, request, booking_id):
        """Times on one day to which the booking can be moved. Its own time does not count as taken."""
        booking = get_my_booking(request, booking_id)
        return _free_times(request, services.service_to_move(booking), CUSTOMER_NOTICE, booking)

    @extend_schema(request=MoveSerializer, responses=MyBookingSerializer)
    def put(self, request, booking_id):
        """Move the booking before it begins. The price and duration stay."""
        booking = get_my_booking(request, booking_id)
        data = self.validated(MoveSerializer).validated_data
        booking = services.move_booking(
            booking, data["starts_at"], Booking.Side.CUSTOMER, data.get("provider_id"))
        return Response(MyBookingSerializer(booking).data)


class MoveMyBookingNextDayView(VendorAPIView):
    @extend_schema(parameters=[NextDayQuerySerializer], responses=NextDaySerializer)
    def get(self, request, booking_id):
        """The next day to which the booking can be moved."""
        booking = get_my_booking(request, booking_id)
        return _next_free_day(request, services.service_to_move(booking), CUSTOMER_NOTICE, booking)


class VendorBookingsAPIView(TeamAPIView):
    def bookings(self):
        """The owner and admins see all bookings of the business, staff only their own."""
        bookings = Booking.objects.filter(vendor=self.vendor)
        return bookings if self.me.is_manager else bookings.filter(provider=self.me.user_id)

    def get_booking(self, booking_id) -> Booking:
        return get_object_or_404(
            self.bookings().select_related("service__vendor", "vendor", "customer"), pk=booking_id)

    def allowed_provider(self, member_id):
        """Staff can only give bookings to themselves."""
        if self.me.is_manager:
            return member_id
        if member_id not in (None, self.me.pk):
            raise PermissionDenied(_("You can only enter bookings with yourself."))
        return self.me.pk

    def data(self, bookings):
        services.mark_conflicts(self.vendor, bookings)
        return VendorBookingSerializer(bookings, many=True).data


class VendorBookingListView(VendorBookingsAPIView):
    @extend_schema(parameters=[WhenSerializer], responses=VendorBookingSerializer(many=True))
    def get(self, request, vendor_id):
        """Staff see only bookings with them. Paginated with ?page=."""
        page, paginator = _page(request, self, self.bookings())
        return paginator.get_paginated_response(self.data(page))

    @extend_schema(request=EnterBookingSerializer, responses={201: VendorBookingSerializer})
    def post(self, request, vendor_id):
        """Enter a booking for a customer who called. Only free times; staff only for themselves."""
        data = self.validated(EnterBookingSerializer).validated_data
        booking = services.enter_booking(
            get_public_service(vendor_id, data["service_id"]), data["starts_at"],
            data["customer_name"], data.get("customer_phone", ""),
            self.allowed_provider(data.get("provider_id")), actor=request.user,
            seen_price=data["seen_price"],
        )
        return Response(self.data([booking])[0], status=status.HTTP_201_CREATED)


class VendorDayView(VendorBookingsAPIView):
    @extend_schema(parameters=[BookedDayQuerySerializer], responses=VendorBookingSerializer(many=True))
    def get(self, request, vendor_id):
        """All bookings on one day, without cancelled ones. Staff see only bookings with them."""
        query = BookedDayQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        data = query.validated_data
        return Response(self.data(list(services.bookings_on(
            self.bookings(), self.vendor, data["date"], data.get("provider_id")))))


class VendorFreeTimesView(TeamAPIView):
    @extend_schema(parameters=[DayQuerySerializer], responses=FreeTimeSerializer(many=True))
    def get(self, request, vendor_id, service_id):
        """For bookings the business enters itself: also times that are too soon for customers."""
        return _free_times(request, get_public_service(vendor_id, service_id), NO_NOTICE)


class VendorNextFreeDayView(TeamAPIView):
    @extend_schema(parameters=[NextDayQuerySerializer], responses=NextDaySerializer)
    def get(self, request, vendor_id, service_id):
        """The next day with a free time for a booking the business enters itself."""
        return _next_free_day(request, get_public_service(vendor_id, service_id), NO_NOTICE)


class VendorBookingStatusView(VendorBookingsAPIView):
    @extend_schema(request=StatusSerializer, responses=VendorBookingSerializer)
    def put(self, request, vendor_id, booking_id):
        """Cancel, or say after the beginning whether the customer came. Cannot be undone."""
        booking = get_object_or_404(self.bookings(), pk=booking_id)
        new_status = self.validated(StatusSerializer).validated_data["status"]
        booking = services.set_status(booking, new_status, actor=request.user)
        return Response(self.data([booking])[0])


class MoveVendorBookingView(VendorBookingsAPIView):
    @extend_schema(parameters=[DayQuerySerializer], responses=FreeTimeSerializer(many=True))
    def get(self, request, vendor_id, booking_id):
        """Times on one day to which the booking can be moved. Its own time does not count as taken."""
        booking = self.get_booking(booking_id)
        return _free_times(request, services.service_to_move(booking), NO_NOTICE, booking)

    @extend_schema(request=MoveSerializer, responses=VendorBookingSerializer)
    def put(self, request, vendor_id, booking_id):
        """Move the booking before it begins. Staff can only move theirs, and not to others."""
        booking = self.get_booking(booking_id)
        data = self.validated(MoveSerializer).validated_data
        booking = services.move_booking(
            booking, data["starts_at"], Booking.Side.BUSINESS,
            self.allowed_provider(data.get("provider_id")), actor=request.user,
        )
        return Response(self.data([booking])[0])


class MoveVendorBookingNextDayView(VendorBookingsAPIView):
    @extend_schema(parameters=[NextDayQuerySerializer], responses=NextDaySerializer)
    def get(self, request, vendor_id, booking_id):
        """The next day to which the booking can be moved."""
        booking = self.get_booking(booking_id)
        return _next_free_day(request, services.service_to_move(booking), NO_NOTICE, booking)
