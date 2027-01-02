from django.dispatch import receiver

from users.signals import account_exporting
from vendors.signals import retention_applying, vendor_erasing

from .services import delete_old_complaints, export_complaints


@receiver(account_exporting)
def on_account_exporting(sender, user, **kwargs):
    return {"complaints": export_complaints(user)}


@receiver(retention_applying)
def on_retention_applying(sender, **kwargs):
    return {"closed complaints": delete_old_complaints()}


@receiver(vendor_erasing)
def on_vendor_erasing(sender, vendor, **kwargs):
    vendor.complaints.all().delete()
