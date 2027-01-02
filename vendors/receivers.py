from django.dispatch import receiver

from users.signals import account_blocking, account_deleting, account_exporting
from .models import VendorMember
from .services import block_vendor, export_user_data, forget_user


@receiver(account_deleting)
def on_account_deleting(sender, user, **kwargs):
    forget_user(user)


@receiver(account_blocking)
def on_account_blocking(sender, user, reason, **kwargs):
    """Nobody would be left to run what they own."""
    for member in user.vendor_memberships.filter(
        role=VendorMember.Role.OWNER, vendor__is_active=True).select_related("vendor"):
        block_vendor(member.vendor, reason)


@receiver(account_exporting)
def on_account_exporting(sender, user, **kwargs):
    return export_user_data(user)
