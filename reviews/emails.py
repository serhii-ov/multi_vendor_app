"""Emails about reviews. Call inside the transaction of the change."""

from django.conf import settings
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.translation import gettext as _

from common.links import page_link
from outbox.services import queue_email
from vendors.models import VendorMember

from .models import Review


def send_new_review(review: Review) -> None:
    _to_owner(review, _("New review of %(name)s"), "new_review")


def send_answer_removed(review: Review, note: str) -> None:
    _to_owner(review, _("We have removed an answer of %(name)s"), "answer_removed", note=note)


def send_answered(review: Review) -> None:
    _to_customer(review, _("%(name)s has answered your review"), "answered")


def send_decision(review: Review) -> None:
    published = review.status == Review.Status.PUBLISHED
    subject = _("Your review of %(name)s is published") if published else _("We have removed your review of %(name)s")
    _to_customer(review, subject, "decision", published=published)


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
        _send(owner.user, review, subject, template, f"businesses/{review.vendor_id}/reviews", context)


def _to_customer(review: Review, subject: str, template: str, **context) -> None:
    if review.booking.customer.is_active:
        _send(review.booking.customer, review, subject, template, f"b/{review.vendor_id}", context)


def _send(user, review: Review, subject: str, template: str, path: str, context: dict) -> None:
    """The review itself is not in the email: it may contain anything, and may change."""
    name = review.vendor.name
    queue_email(user.email, subject % {"name": name}, render_to_string(f"reviews/emails/{template}.txt", {
        "first_name": user.first_name, "name": name, "review": review, "link": page_link(path), **context,
    }))
