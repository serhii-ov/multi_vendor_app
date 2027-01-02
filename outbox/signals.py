"""Lets other apps add emails that are due, without this app knowing them."""

from django.dispatch import Signal

# Sent by the command send_emails each time it looks for waiting emails.
sending = Signal()
