"""Writing, answering, reporting and removing reviews. Access is checked in the views."""

from datetime import timedelta

from django.db import transaction
from django.db.models import Avg, F, Q
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework import status

from audit.services import Action, record
from bookings.models import Booking
from vendors.models import Vendor
from vendors.services import VendorError

from . import emails
from .models import Review

Status = Review.Status

WRITE_WITHIN = timedelta(days=30)  # after the booking; also in the texts of the frontend


def reviewable_bookings(user):
    """
    Those of `user` that are over, whatever the business says about them: it must not be able
    to prevent a bad review by not marking the booking as completed, or by cancelling it
    once it has begun. Nobody reviews themselves or a business they work for.
    """
    now = timezone.now()
    return Booking.objects.filter(
        Q(ends_at__lte=now) | Q(status=Booking.Status.COMPLETED),
        customer=user, ends_at__gt=now - WRITE_WITHIN, vendor__is_active=True,
    ).exclude(status=Booking.Status.CANCELLED, cancelled_at__lt=F("starts_at")).exclude(provider=user).exclude(
        vendor__in=Vendor.objects.filter(memberships__user=user))


def save_review(user, booking: Booking, rating: int, text: str) -> Review:
    """Write the review of a booking, or change it."""
    with transaction.atomic():
        # Locked, so that two requests do not both create one
        booking = reviewable_bookings(user).select_for_update(of=("self",), no_key=True).filter(
            pk=booking.pk).first()
        if booking is None:
            raise VendorError(
                _("You can write or change a review from the end of a booking until %(days)s days after it.")
                % {"days": WRITE_WITHIN.days},
                "not_reviewable", status.HTTP_409_CONFLICT,
            )
        now = timezone.now()
        review = Review.objects.select_for_update(no_key=True).filter(booking=booking).first()
        if review is None:
            # Perhaps the customer did not come, perhaps the business fears the review.
            needs_check = booking.status in (Booking.Status.NO_SHOW, Booking.Status.CANCELLED)
            review = Review.objects.create(
                booking=booking, vendor=booking.vendor, rating=rating, text=text, created_at=now,
                status=Status.PENDING if needs_check else Status.PUBLISHED,
            )
            if not needs_check:
                emails.send_new_review(review)
        else:
            _refuse_if_removed(review)
            if (rating, text) == (review.rating, review.text):
                return review
            needs_check = review.checked_at is not None and review.status != Status.PENDING
            review.rating, review.text, review.edited_at = rating, text, now
            if needs_check:  # an administrator accepted the old text only
                review.status = Status.PENDING
            review.save()
        if needs_check:
            emails.send_to_check(review)
        return review


def delete_review(review: Review) -> None:
    with transaction.atomic():
        review = _locked(review)
        _refuse_if_removed(review)  # or it could be written again
        review.delete()


def answer_review(review: Review, answer: str, actor) -> Review:
    """Once: an answer cannot be changed."""
    with transaction.atomic():
        review = _locked_published(review)
        if review.answered_at:
            raise VendorError(
                _("This review has already been answered."), "already_answered", status.HTTP_409_CONFLICT)
        review.answer, review.answered_at = answer, timezone.now()
        review.save()
        record(Action.REVIEW_ANSWERED, vendor=review.vendor, actor=actor)
        emails.send_answered(review)
        return review


def report_review(review: Review, reason: str, actor) -> Review:
    """The review stays visible until an administrator decides."""
    with transaction.atomic():
        review = _locked_published(review)
        if not review.can_report:
            raise VendorError(
                _("This review has already been reported or checked."), "already_reported",
                status.HTTP_409_CONFLICT,
            )
        review.reported_at, review.report_reason = timezone.now(), reason
        review.save()
        record(Action.REVIEW_REPORTED, vendor=review.vendor, actor=actor, note=reason)
        emails.send_to_check(review)
        return review


def check_review(review: Review, publish: bool, note: str = "") -> Review:
    """The decision of an administrator. A removal can be taken back later by publishing."""
    with transaction.atomic():
        review = _locked(review)
        before = review.status
        review.status = Status.PUBLISHED if publish else Status.REMOVED
        review.note = "" if publish else note
        review.checked_at = timezone.now()
        review.save()
        if review.status != before:
            emails.send_decision(review)
            if publish:
                emails.send_new_review(review)
            elif before == Status.PUBLISHED:  # else the business has never seen it
                record(Action.REVIEW_REMOVED, vendor=review.vendor)
        return review


def remove_answer(review: Review, note: str) -> Review:
    """The business cannot write another one."""
    with transaction.atomic():
        review = _locked(review)
        review.answer = ""
        review.save()
        record(Action.ANSWER_REMOVED, vendor=review.vendor, note=note)
        emails.send_answer_removed(review, note)
        return review


def _locked(review: Review) -> Review:
    review = Review.objects.select_for_update(of=("self",), no_key=True).select_related(
        "vendor", "booking__customer").filter(pk=review.pk).first()
    if review is None:
        raise VendorError(
            _("The customer has deleted this review."), "deleted", status.HTTP_409_CONFLICT)
    return review


def _locked_published(review: Review) -> Review:
    review = _locked(review)
    if review.status != Status.PUBLISHED:
        raise VendorError(
            _("This review is no longer published."), "not_published", status.HTTP_409_CONFLICT)
    return review


def _refuse_if_removed(review: Review) -> None:
    if review.status == Status.REMOVED:
        raise VendorError(
            _("We have removed this review, so it cannot be changed."), "removed", status.HTTP_409_CONFLICT)


def published_reviews(vendor: Vendor):
    return vendor.reviews.filter(status=Status.PUBLISHED).select_related("booking__customer")


def average_rating(vendor: Vendor) -> float | None:
    average = vendor.reviews.filter(status=Status.PUBLISHED).aggregate(value=Avg("rating"))["value"]
    return average and round(float(average), 1)


def export_user_reviews(user) -> list[dict]:
    return [
        {
            "business": r.vendor.name, "booking_starts_at": r.booking.starts_at, "rating": r.rating,
            "text": r.text, "status": r.status, "created_at": r.created_at, "answer": r.answer,
        }
        for r in Review.objects.filter(booking__customer=user).select_related("vendor", "booking")
    ]


def export_vendor_reviews(vendor: Vendor) -> list[dict]:
    """Only what the business sees in the app."""
    return [
        {
            "customer": r.booking.customer_name, "booking_starts_at": r.booking.starts_at,
            "rating": r.rating, "text": r.text, "created_at": r.created_at, "answer": r.answer,
        }
        for r in published_reviews(vendor)
    ]
