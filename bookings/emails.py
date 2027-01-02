"""
Emails about bookings. Call inside the transaction of the change.

The text is written at once, because an account that is being deleted has no name or address
afterwards. It is sent later, see outbox/.
"""

from zoneinfo import ZoneInfo

from django.template.loader import render_to_string
from django.utils.formats import date_format
from django.utils.translation import gettext as _

from common.links import page_link
from common.money import format_price
from outbox.services import queue_email
from vendors.models import VendorMember

from .calendar_file import calendar_file
from .models import Booking

# The templates that tell customers when to come
WITH_CALENDAR = {"created_customer", "moved_customer"}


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


def send_reminder(booking: Booking) -> None:
    """Of no use once the booking has begun."""
    _send(booking.customer, _("Reminder: %(what)s"), "reminder", booking, expires_at=booking.starts_at)


def send_moved(booking: Booking, old_start, old_provider, side: str, actor=None) -> None:
    """To everyone concerned, except the member of the team who moved it."""
    context = {
        "old_when": _format(old_start, booking), "by_business": side == Booking.Side.BUSINESS,
        "is_new": booking.provider != old_provider, "same_time": booking.starts_at == old_start,
    }
    subject = _("Booking changed: %(what)s") if context["same_time"] else _("Booking moved: %(what)s")
    _send(booking.customer, subject, "moved_customer", booking, context)
    if actor != booking.provider:
        _send(booking.provider, subject, "moved_provider", booking, context)
    if old_provider not in (booking.provider, actor):
        _send(old_provider, _("Booking no longer with you: %(what)s"), "moved_away", booking, context, old_start)


def send_affected(member: VendorMember, bookings: list[Booking]) -> None:
    """To the owner: these no longer fit the work time of `member`."""
    vendor = member.vendor
    owner = vendor.memberships.filter(role=VendorMember.Role.OWNER).select_related("user").first()
    if owner is None:
        return
    person = member.user.get_full_name()
    queue_email(
        owner.user.email,
        _("Bookings with %(person)s need your attention") % {"person": person},
        render_to_string("bookings/emails/affected.txt", {
            "person": person, "name": vendor.name, "link": page_link(f"businesses/{vendor.pk}/bookings?view=upcoming"),
            "bookings": [{"when": _format(b.starts_at, b), "service_name": b.service_name} for b in bookings],
        }),
    )


def _shown_at(booking: Booking) -> str:
    """Where the page with the bookings of a business shows this one."""
    if booking.status == Booking.Status.CANCELLED:
        return "view=past"
    return f"date={booking.starts_at.astimezone(ZoneInfo(booking.vendor.timezone)).date()}"


def _format(moment, booking: Booking) -> str:
    return date_format(moment.astimezone(ZoneInfo(booking.vendor.timezone)), "j F Y, H:i")


def _send(user, subject: str, template: str, booking: Booking, context=None, starts_at=None, expires_at=None) -> None:
    """`starts_at`: the time the email is about, if it is not that of the booking."""
    if user is None or not user.is_active:  # None: a guest, whose email address is not known
        return
    local = (starts_at or booking.starts_at).astimezone(ZoneInfo(booking.vendor.timezone))
    when = date_format(local, "j F Y, H:i")
    text = render_to_string(f"bookings/emails/{template}.txt", {
        "booking": booking,
        "vendor": booking.vendor,
        "first_name": user.first_name,
        "customer": booking.customer_name,
        "provider": booking.provider.get_full_name(),
        "price": format_price(booking.price, booking.currency),
        "when": f"{date_format(local, 'l')}, {when}",
        "my_bookings_url": page_link("bookings"),
        "vendor_bookings_url": page_link(f"businesses/{booking.vendor_id}/bookings?{_shown_at(booking)}"),
        "page_url": page_link(f"b/{booking.vendor_id}"),
        **(context or {}),
    })
    queue_email(
        user.email, subject % {"what": f"{booking.service_name}, {when}"}, text, expires_at=expires_at,
        calendar=calendar_file(booking) if template in WITH_CALENDAR else "",
    )

