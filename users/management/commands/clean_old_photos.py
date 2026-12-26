from django.core.management.base import BaseCommand

from users.services import clean_old_photos


class Command(BaseCommand):
    help = "Once: shrink photos uploaded earlier and remove their hidden data, such as the GPS position."

    def handle(self, *args, **options):
        self.stdout.write(self.style.SUCCESS(f"Processed {clean_old_photos()} photo(s)."))
