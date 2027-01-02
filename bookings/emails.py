"""
Emails about bookings. Call inside the transaction of the change.

The text is written at once, because an account that is being deleted has no name or address
afterwards. It is sent after the commit; a failure is only logged.
"""

from functools import partial
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.template.loader import render_to_string
from django.utils.formats import date_format
from django.utils.translation import gettext as _

from .models import Booking


def send_created(booking: Booking, actor=None) -> None:
    """`actor` is the member of the team who entered the booking, if it was not the customer."""
    _send(booking.customer, _("Booking confirmed: %(what)s"), "created_customer", booking)
    if actor != booking.provider:
        _send(booking.provider, _("New booking: %(what)s"), "created_provider", booking)


def send_cancelled(booking: Booking, actor=None) -> None:
    """To everyone concerned, except the one who cancelled it."""
    subject = _("Booking cancelled: %(what)s")
    if booking.cancelled_by == Booking.Side.BUSINESS:
        _send(booking.customer, subject, "cancelled_customer", booking)
    if actor != booking.provider:
        _send(booking.provider, subject, "cancelled_provider", booking)


def send_moved(booking: Booking, old_start, old_provider, side: str, actor=None) -> None:
    """To everyone concerned, except the member of the team who moved it."""
    context = {
        "old_when": _format(old_start, booking), "by_business": side == Booking.Side.BUSINESS,
        "is_new": booking.provider != old_provider,
    }
    subject = _("Booking moved: %(what)s")
    _send(booking.customer, subject, "moved_customer", booking, context)
    if actor != booking.provider:
        _send(booking.provider, subject, "moved_provider", booking, context)
    if old_provider not in (booking.provider, actor):
        _send(old_provider, _("Booking no longer with you: %(what)s"), "moved_away", booking, context, old_start)


def _format(moment, booking: Booking) -> str:
    return date_format(moment.astimezone(ZoneInfo(booking.vendor.timezone)), "j F Y, H:i")


def _send(user, subject: str, template: str, booking: Booking, context=None, starts_at=None) -> None:
    """`starts_at`: the time the email is about, if it is not that of the booking."""
    if user is None or not user.is_active:  # None: a guest, whose email address is not known
        return
    local = (starts_at or booking.starts_at).astimezone(ZoneInfo(booking.vendor.timezone))
    when = date_format(local, "j F Y, H:i")
    transaction.on_commit(partial(
        send_mail,
        subject=subject % {"what": f"{booking.service_name}, {when}"},
        message=render_to_string(f"bookings/emails/{template}.txt", {
            "booking": booking,
            "vendor": booking.vendor,
            "first_name": user.first_name,
            "customer": booking.customer_name,
            "provider": booking.provider.get_full_name(),
            "when": f"{date_format(local, 'l')}, {when}",
            **(context or {}),
        }),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[user.email],
    ), robust=True)
