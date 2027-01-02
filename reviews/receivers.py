from django.dispatch import receiver

from users.signals import account_exporting
from vendors.signals import vendor_erasing, vendor_exporting

from .services import export_user_reviews, export_vendor_reviews


@receiver(account_exporting)
def on_account_exporting(sender, user, **kwargs):
    return {"reviews": export_user_reviews(user)}


@receiver(vendor_exporting)
def on_vendor_exporting(sender, vendor, **kwargs):
    return {"reviews": export_vendor_reviews(vendor)}


@receiver(vendor_erasing)
def on_vendor_erasing(sender, vendor, **kwargs):
    vendor.reviews.all().delete()
