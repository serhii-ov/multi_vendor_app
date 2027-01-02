from django.dispatch import Signal

# Sent by delete_account() inside its transaction, before the data is erased, so
# other apps can clean up what they hold about the user. Argument: user.
account_deleting = Signal()

# Sent by export_account(). Receivers return a dict to add to the user's data export.
# Argument: user.
account_exporting = Signal()

# Sent by block_user() inside its transaction. Arguments: user, reason.
account_blocking = Signal()
