from django.utils import timezone

from users.models import PendingRegistration


def purge_expired_registrations() -> int:
    """Unfinished sign-ups and the empty rows of completed ones."""
    deleted, _details = PendingRegistration.objects.filter(expires_at__lte=timezone.now()).delete()
    return deleted
