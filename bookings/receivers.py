from django.dispatch import receiver

from outbox.signals import sending
from users.signals import account_blocking, account_deleting, account_exporting
from vendors.signals import (
    member_leaving, retention_applying, timezone_changing, vendor_closing, vendor_erasing,
    vendor_exporting, work_time_changed,
)

from .models import Booking
from .services import (
    cancel_all, erase_guest_phones, erase_guests, export_user_bookings, export_vendor_bookings,
    future_bookings, queue_reminders, refuse_if_booked, refuse_if_times_change, report_affected,
)


@receiver(sending)
def on_sending(sender, **kwargs):
    queue_reminders()


@receiver(member_leaving)
def on_member_leaving(sender, member, **kwargs):
    refuse_if_booked(member)


@receiver(timezone_changing)
def on_timezone_changing(sender, vendor, timezone, **kwargs):
    refuse_if_times_change(vendor, timezone)


@receiver(work_time_changed)
def on_work_time_changed(sender, member, before, by_platform, **kwargs):
    return report_affected(member, before, by_platform)


@receiver(vendor_closing)
def on_vendor_closing(sender, vendor, actor, **kwargs):
    cancel_all(future_bookings().filter(vendor=vendor), Booking.Side.BUSINESS, actor)


@receiver(vendor_erasing)
def on_vendor_erasing(sender, vendor, **kwargs):
    erase_guests(vendor)


@receiver(retention_applying)
def on_retention_applying(sender, **kwargs):
    return {"phone numbers in past bookings": erase_guest_phones()}


@receiver(account_blocking)
def on_account_blocking(sender, user, **kwargs):
    """As below, but the history shows the platform."""
    cancel_all(future_bookings().filter(customer=user), Booking.Side.CUSTOMER)
    cancel_all(future_bookings().filter(provider=user), Booking.Side.BUSINESS)


@receiver(account_deleting)
def on_account_deleting(sender, user, **kwargs):
    cancel_all(future_bookings().filter(customer=user), Booking.Side.CUSTOMER)
    cancel_all(future_bookings().filter(provider=user), Booking.Side.BUSINESS, user)


@receiver(account_exporting)
def on_account_exporting(sender, user, **kwargs):
    return export_user_bookings(user)


@receiver(vendor_exporting)
def on_vendor_exporting(sender, vendor, **kwargs):
    return {"bookings": export_vendor_bookings(vendor)}
