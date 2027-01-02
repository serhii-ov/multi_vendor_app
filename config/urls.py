from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import (
    SpectacularAPIView, SpectacularRedocView, SpectacularSwaggerView,
    )

from bookings import views as bookings
from categories.views import CategoryListView
from complaints.views import ComplaintView
from outbox.views import HealthView
from reviews import views as reviews
from services.catalog import CatalogCategoriesView, CatalogView
from services.public import PublicVendorView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/health/", HealthView.as_view(), name="health"),
    
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    # Optional UI:
    path(
        'api/schema/swagger-ui/', 
        SpectacularSwaggerView.as_view(url_name='schema'), 
        name='swagger-ui'
        ),
    path(
        'api/schema/redoc/', 
        SpectacularRedocView.as_view(url_name='schema'), 
        name='redoc'
        ),


    path("api/v1/auth/", include("users.urls")),
    path("api/v1/vendors/", include("vendors.urls")),
    path("api/v1/vendors/<uuid:vendor_id>/services/", include("services.urls")),
    path("api/v1/public/categories/", CategoryListView.as_view(), name="categories"),
    path("api/v1/public/services/", CatalogView.as_view(), name="catalog"),
    path("api/v1/public/services/categories/", CatalogCategoriesView.as_view(), name="catalog-categories"),
    path("api/v1/public/vendors/<uuid:vendor_id>/", PublicVendorView.as_view(), name="public-vendor"),
    path(
        "api/v1/public/vendors/<uuid:vendor_id>/services/<uuid:service_id>/free-times/",
        bookings.FreeTimesView.as_view(), name="free-times",
    ),
    path(
        "api/v1/public/vendors/<uuid:vendor_id>/services/<uuid:service_id>/next-free-day/",
        bookings.NextFreeDayView.as_view(), name="next-free-day",
    ),
    path("api/v1/bookings/", bookings.MyBookingListView.as_view(), name="my-bookings"),
    path(
        "api/v1/bookings/<uuid:booking_id>/cancel/",
        bookings.CancelMyBookingView.as_view(), name="my-booking-cancel",
    ),
    path(
        "api/v1/bookings/<uuid:booking_id>/time/",
        bookings.MoveMyBookingView.as_view(), name="my-booking-time",
    ),
    path(
        "api/v1/bookings/<uuid:booking_id>/time/next-free-day/",
        bookings.MoveMyBookingNextDayView.as_view(), name="my-booking-next-free-day",
    ),
    path(
        "api/v1/vendors/<uuid:vendor_id>/bookings/",
        bookings.VendorBookingListView.as_view(), name="vendor-bookings",
    ),
    path(
        "api/v1/vendors/<uuid:vendor_id>/bookings/day/",
        bookings.VendorDayView.as_view(), name="vendor-day",
    ),
    path(
        "api/v1/vendors/<uuid:vendor_id>/services/<uuid:service_id>/free-times/",
        bookings.VendorFreeTimesView.as_view(), name="vendor-free-times",
    ),
    path(
        "api/v1/vendors/<uuid:vendor_id>/services/<uuid:service_id>/next-free-day/",
        bookings.VendorNextFreeDayView.as_view(), name="vendor-next-free-day",
    ),
    path(
        "api/v1/vendors/<uuid:vendor_id>/bookings/<uuid:booking_id>/status/",
        bookings.VendorBookingStatusView.as_view(), name="vendor-booking-status",
    ),
    path(
        "api/v1/vendors/<uuid:vendor_id>/bookings/<uuid:booking_id>/time/",
        bookings.MoveVendorBookingView.as_view(), name="vendor-booking-time",
    ),
    path(
        "api/v1/vendors/<uuid:vendor_id>/bookings/<uuid:booking_id>/time/next-free-day/",
        bookings.MoveVendorBookingNextDayView.as_view(), name="vendor-booking-next-free-day",
    ),
    path(
        "api/v1/public/vendors/<uuid:vendor_id>/reviews/",
        reviews.PublicReviewListView.as_view(), name="public-reviews",
    ),
    path(
        "api/v1/public/vendors/<uuid:vendor_id>/complaints/", ComplaintView.as_view(), name="complaints",
    ),
    path("api/v1/reviews/", reviews.MyReviewListView.as_view(), name="my-reviews"),
    path("api/v1/bookings/<uuid:booking_id>/review/", reviews.MyReviewView.as_view(), name="my-review"),
    path(
        "api/v1/vendors/<uuid:vendor_id>/reviews/",
        reviews.VendorReviewListView.as_view(), name="vendor-reviews",
    ),
    path(
        "api/v1/vendors/<uuid:vendor_id>/reviews/<uuid:review_id>/answer/",
        reviews.AnswerReviewView.as_view(), name="review-answer",
    ),
    path(
        "api/v1/vendors/<uuid:vendor_id>/reviews/<uuid:review_id>/report/",
        reviews.ReportReviewView.as_view(), name="review-report",
    ),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
