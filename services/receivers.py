from django.dispatch import receiver

from users.signals import account_exporting
from vendors.signals import currency_changing, vendor_erasing, vendor_exporting

from .services import export_services, export_user_services, refuse_currency_without_cents


@receiver(currency_changing)
def on_currency_changing(sender, vendor, **kwargs):
    refuse_currency_without_cents(vendor)


@receiver(account_exporting)
def on_account_exporting(sender, user, **kwargs):
    return {"services": export_user_services(user)}


@receiver(vendor_exporting)
def on_vendor_exporting(sender, vendor, **kwargs):
    return {"services": export_services(vendor)}


@receiver(vendor_erasing)
def on_vendor_erasing(sender, vendor, **kwargs):
    vendor.services.all().delete()
