from django.core.management.base import BaseCommand

from users.services import purge_expired_registrations


class Command(BaseCommand):
    help = "Delete registrations past their expiry, finished or not. Run from cron, e.g. hourly."

    def handle(self, *args, **options):
        count = purge_expired_registrations()
        self.stdout.write(self.style.SUCCESS(f"Deleted {count} expired registration(s)."))
