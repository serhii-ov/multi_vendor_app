"""Writing, answering, reporting and removing reviews. Access is checked in the views."""

from datetime import timedelta

from django.db import transaction
from django.db.models import Avg, Exists, F, OuterRef, Q
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework import status

from audit.services import Action, record
from bookings.models import Booking
from vendors.models import Vendor, VendorMember
from vendors.services import VendorError

from . import emails
from .models import Review, ReviewRequest

Status = Review.Status

WRITE_WITHIN = timedelta(days=30)  # after the booking; also in the texts of the frontend
ASK_AFTER = timedelta(days=1)  # after the booking
ASK_WITHIN = timedelta(days=3)  # later if the command was not running, but not about old bookings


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
        elif review.status == Status.DELETED:
            # Or deleting and writing again would avoid the check
            needs_check = True
            review.rating, review.text, review.status = rating, text, Status.PENDING
            review.created_at, review.edited_at = now, None
            review.save()
        else:
            _refuse_if_removed(review)
            was_outdated = review.answer_outdated
            if (rating, text) == (review.rating, review.text):
                return review
            needs_check = review.checked_at is not None and review.status != Status.PENDING
            review.rating, review.text, review.edited_at = rating, text, now
            if needs_check:  # an administrator accepted the old text only
                review.status = Status.PENDING
            review.save()
            if review.answer_outdated and not was_outdated and review.status == Status.PUBLISHED:
                emails.send_changed(review)
        if needs_check:
            emails.send_to_check(review)
        return review


def delete_review(review: Review) -> None:
    with transaction.atomic():
        review = _locked(review)
        if not (review.checked_at or review.reported_at):
            review.delete()
            return
        # An empty row remains, so that the next one cannot avoid our check or decision.
        if review.status != Status.REMOVED:
            review.status = Status.DELETED
        review.rating, review.text, review.edited_at = None, "", None
        review.answer, review.answered_at = "", None
        review.report_reason, review.reported_at = "", None
        review.save()


def answer_review(review: Review, answer: str, seen: str, actor) -> Review:
    """`seen` is the version of the review that the business has read."""
    with transaction.atomic():
        review = _locked_published(review)
        if seen != review.version:
            raise VendorError(
                _("The customer has changed this review. Reload the page and read it again."), "changed",
                status.HTTP_409_CONFLICT,
            )
        if not review.can_answer:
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
        if review.rating is None:
            raise _deleted()
        before = review.status
        review.status = Status.PUBLISHED if publish else Status.REMOVED
        review.note = "" if publish else note
        review.checked_at = timezone.now()
        review.save()
        if review.status != before:
            emails.send_decision(review)
            if publish:
                emails.send_changed(review) if review.answer_outdated else emails.send_new_review(review)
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
    if review is None or review.status == Status.DELETED:
        raise _deleted()
    return review


def _deleted() -> VendorError:
    return VendorError(
        _("The customer has deleted this review."), "deleted", status.HTTP_409_CONFLICT)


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


def reviews_by(user):
    return Review.objects.filter(booking__customer=user).exclude(status=Status.DELETED)


def queue_requests() -> int:
    """Ask customers for a review the day after. Returns how many. May run several times at once."""
    now = timezone.now()
    bookings = Booking.objects.filter(
        ends_at__gt=now - ASK_WITHIN, ends_at__lte=now - ASK_AFTER,
        status__in=[Booking.Status.CONFIRMED, Booking.Status.COMPLETED],
        vendor__is_active=True, customer__is_active=True, customer__wants_review_emails=True,
    ).exclude(provider=F("customer")).exclude(
        Exists(VendorMember.objects.filter(vendor=OuterRef("vendor"), user=OuterRef("customer"))),
    ).exclude(
        Exists(Review.objects.filter(vendor=OuterRef("vendor"), booking__customer=OuterRef("customer"))),
    ).exclude(
        Exists(ReviewRequest.objects.filter(vendor=OuterRef("vendor"), customer=OuterRef("customer"))),
    ).select_related("vendor", "customer")
    count = 0
    for booking in bookings:
        with transaction.atomic():
            # Waits for another command that is asking the same customer
            _request, created = ReviewRequest.objects.get_or_create(
                vendor=booking.vendor, customer=booking.customer)
            if created:
                emails.send_request(booking)
                count += 1
    return count


def export_user_reviews(user) -> list[dict]:
    return [
        {
            "business": r.vendor.name, "booking_starts_at": r.booking.starts_at, "rating": r.rating,
            "text": r.text, "status": r.status, "created_at": r.created_at, "answer": r.answer,
        }
        for r in reviews_by(user).select_related("vendor", "booking")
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
