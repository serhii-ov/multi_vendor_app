import logging
import signal
from threading import Event

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from outbox.services import send_queued_emails
from outbox.signals import sending

logger = logging.getLogger(__name__)

PAUSE = 2  # seconds between two looks at the queue
PAUSE_AFTER_ERROR = 60


class Command(BaseCommand):
    help = "Send the emails that are waiting, and reminders. Keep it running with --watch."

    def add_arguments(self, parser):
        parser.add_argument("--watch", action="store_true", help="Go on until stopped.")

    def handle(self, *args, **options):
        if not options["watch"]:
            sending.send_robust(sender=Command)  # Django logs errors
            self.stdout.write(f"Sent: {send_queued_emails()}")
            return
        # Finish the present email before stopping, or it would be sent again.
        stop = Event()
        for name in (signal.SIGTERM, signal.SIGINT):
            signal.signal(name, lambda *_: stop.set())
        self.stdout.write("Sending emails. Stop with Ctrl+C.")
        self.stdout.flush()
        while not stop.is_set():
            close_old_connections()  # one that broke would never recover
            pause = PAUSE
            try:
                sending.send_robust(sender=Command)  # Django logs errors
                send_queued_emails()
            except Exception as exc:  # the mail server or the database: both may come back
                logger.error("Emails are waiting: %s: %s", type(exc).__name__, exc)
                pause = PAUSE_AFTER_ERROR
            stop.wait(pause)
