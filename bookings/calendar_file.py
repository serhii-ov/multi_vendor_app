"""An .ics file (RFC 5545) with which customers add a booking to their calendar."""

from datetime import datetime, timezone as dt_timezone

from django.utils import timezone
from django.utils.translation import gettext as _

from common.links import page_link

from .models import Booking


def calendar_file(booking: Booking) -> str:
    """
    The times are in UTC, so every calendar shows them on its own clocks. The file of a moved
    booking has the same UID and a higher SEQUENCE: it replaces the event instead of adding one.
    """
    vendor = booking.vendor
    now = timezone.now()
    notes = [_("With: %(name)s") % {"name": booking.provider.get_full_name()}]
    if vendor.phone_number:
        notes.append(_("Phone: %(number)s") % {"number": vendor.phone_number})
    notes.append(_("Move or cancel it under \"My bookings\".") + page_link("bookings"))
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Booking Marketplace//Bookings//EN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:{booking.pk}@booking-marketplace",
        f"SEQUENCE:{max(0, int((now - booking.created_at).total_seconds()))}",
        f"DTSTAMP:{_utc(now)}",
        f"DTSTART:{_utc(booking.starts_at)}",
        f"DTEND:{_utc(booking.ends_at)}",
        f"SUMMARY:{_text(f'{booking.service_name}, {vendor.name}')}",
        *([f"LOCATION:{_text(vendor.address)}"] if vendor.address else []),
        f"DESCRIPTION:{_text(chr(10).join(notes))}",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return "".join(f"{_fold(line)}\r\n" for line in lines)


def _utc(moment: datetime) -> str:
    return moment.astimezone(dt_timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _text(value: str) -> str:
    for char in "\\;,":
        value = value.replace(char, f"\\{char}")
    return "\\n".join(value.splitlines())


def _fold(line: str) -> str:
    """At most 75 bytes in a row, without cutting a letter into two."""
    rows, size = [""], 0
    for char in line:
        length = len(char.encode())
        if size + length > 75:
            rows.append(" ")
            size = 1
        rows[-1] += char
        size += length
    return "\r\n".join(rows)
