from django.dispatch import receiver

from users.signals import account_deleting, account_exporting
from vendors.signals import member_leaving, vendor_closing, vendor_exporting

from .models import Booking
from .services import (
    cancel_all, export_user_bookings, export_vendor_bookings, future_bookings, refuse_if_booked,
)


@receiver(member_leaving)
def on_member_leaving(sender, member, **kwargs):
    refuse_if_booked(member)


@receiver(vendor_closing)
def on_vendor_closing(sender, vendor, actor, **kwargs):
    cancel_all(future_bookings().filter(vendor=vendor), Booking.Side.BUSINESS, actor)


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
