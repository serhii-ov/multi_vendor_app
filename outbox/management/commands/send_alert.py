from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from common.alerts import send_alert


class Command(BaseCommand):
    help = "Email a text to ALERT_EMAIL: to try it, and for the services in deploy/."

    def add_arguments(self, parser):
        parser.add_argument("text")

    def handle(self, *args, text, **options):
        if not settings.ALERT_EMAIL:
            raise CommandError("Set ALERT_EMAIL first.")
        send_alert(text, f"{text}\n\nSee the log of the server: journalctl -u 'booking-*' --since -2h")
        self.stdout.write("Sent.")
