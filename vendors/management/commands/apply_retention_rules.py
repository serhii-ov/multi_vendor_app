from django.core.management.base import BaseCommand

from vendors.services import apply_retention_rules


class Command(BaseCommand):
    help = "Delete data older than settings.RETENTION allows, for users/ and vendors/. Run daily from cron."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Only show what would be deleted.")

    def handle(self, *args, **options):
        counts = apply_retention_rules(dry_run=options["dry_run"])
        self.stdout.write("Would delete:" if options["dry_run"] else "Deleted:")
        for name, count in counts.items():
            self.stdout.write(f"  {name}: {count}")
