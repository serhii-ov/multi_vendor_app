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


def _send(user, subject: str, template: str, booking: Booking) -> None:
    if user is None or not user.is_active:  # None: a guest, whose email address is not known
        return
    local = booking.starts_at.astimezone(ZoneInfo(booking.vendor.timezone))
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
        }),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[user.email],
    ), robust=True)
