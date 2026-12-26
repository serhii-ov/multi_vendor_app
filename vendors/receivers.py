from django.dispatch import receiver

from users.signals import account_deleting, account_exporting
from .services import export_user_data, forget_user


@receiver(account_deleting)
def on_account_deleting(sender, user, **kwargs):
    forget_user(user)


@receiver(account_exporting)
def on_account_exporting(sender, user, **kwargs):
    return export_user_data(user)
