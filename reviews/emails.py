"""Emails about reviews. Call inside the transaction of the change."""

from django.conf import settings
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.translation import gettext as _

from common.links import page_link
from outbox.services import queue_email
from vendors.models import Vendor, VendorMember

from .models import Review


def send_new_review(review: Review) -> None:
    _to_owner(review, _("New review of %(name)s"), "new_review")


def send_changed(review: Review) -> None:
    _to_owner(review, _("A review of %(name)s has changed"), "changed")


def send_answer_removed(review: Review, note: str) -> None:
    _to_owner(review, _("We have removed an answer of %(name)s"), "answer_removed", note=note)


def send_answered(review: Review) -> None:
    _to_customer(review, _("%(name)s has answered your review"), "answered")


def send_decision(review: Review) -> None:
    published = review.status == Review.Status.PUBLISHED
    subject = _("Your review of %(name)s is published") if published else _("We have removed your review of %(name)s")
    _to_customer(review, subject, "decision", published=published)


def send_request(booking) -> None:
    """Some count this as advertising, so each email says how to get no more of them."""
    _send(
        booking.customer, booking.vendor, _("How was %(name)s?"), "request", "bookings",
        {"profile_link": page_link("")},
    )


def send_to_check(review: Review) -> None:
    """To the administrators."""
    if settings.COMPANY_REVIEW_EMAIL:
        url = reverse("admin:reviews_review_change", args=[review.pk])
        queue_email(
            settings.COMPANY_REVIEW_EMAIL,
            _("Review to check: %(name)s") % {"name": review.vendor.name},
            _("Decide about it in the admin site, under Reviews.") + page_link(url),
        )


def _to_owner(review: Review, subject: str, template: str, **context) -> None:
    owner = review.vendor.memberships.filter(role=VendorMember.Role.OWNER).select_related("user").first()
    if owner:
        _send(owner.user, review.vendor, subject, template, f"businesses/{review.vendor_id}/reviews",
              {"review": review, **context})


def _to_customer(review: Review, subject: str, template: str, **context) -> None:
    if review.booking.customer.is_active:
        _send(review.booking.customer, review.vendor, subject, template, f"b/{review.vendor_id}",
              {"review": review, **context})


def _send(user, vendor: Vendor, subject: str, template: str, path: str, context: dict) -> None:
    """The review itself is not in the email: it may contain anything, and may change."""
    name = vendor.name
    queue_email(user.email, subject % {"name": name}, render_to_string(f"reviews/emails/{template}.txt", {
        "first_name": user.first_name, "name": name, "link": page_link(path), **context,
    }))
