from django.db import models


class PhoneQuota(models.Model):
    """
    SMS codes sent to one phone number, whoever asked for them. Kept apart from the
    sign-ups, which can be deleted or restarted. The number is stored as a hash.
    """

    number = models.CharField(max_length=64, primary_key=True)
    window_start = models.DateTimeField()
    sent = models.PositiveIntegerField(default=0)
    last_sent_at = models.DateTimeField(null=True, db_index=True)

    def __str__(self):
        return f"{self.sent} since {self.window_start:%Y-%m-%d %H:%M}"
