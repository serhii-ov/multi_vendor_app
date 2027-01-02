from django.dispatch import receiver

from outbox.signals import sending
from users.signals import account_deleting, account_exporting
from vendors.signals import vendor_erasing, vendor_exporting

from .models import ReviewRequest
from .services import export_user_reviews, export_vendor_reviews, queue_requests


@receiver(sending)
def on_sending(sender, **kwargs):
    queue_requests()


@receiver(account_deleting)
def on_account_deleting(sender, user, **kwargs):
    ReviewRequest.objects.filter(customer=user).delete()


@receiver(account_exporting)
def on_account_exporting(sender, user, **kwargs):
    return {"reviews": export_user_reviews(user)}


@receiver(vendor_exporting)
def on_vendor_exporting(sender, vendor, **kwargs):
    return {"reviews": export_vendor_reviews(vendor)}


@receiver(vendor_erasing)
def on_vendor_erasing(sender, vendor, **kwargs):
    vendor.reviews.all().delete()
    ReviewRequest.objects.filter(vendor=vendor).delete()
