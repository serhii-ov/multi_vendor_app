from django.db import models


class LoginAttempt(models.Model):
    """
    A failed login, kept only while it counts towards the limit (see services/login.py).
    In the database rather than the cache, so that all server processes share it.
    The email and IP address are stored as hashes.
    """

    account = models.CharField(max_length=64)
    address = models.CharField(max_length=64)
    created_at = models.DateTimeField(db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=["account", "created_at"]),
            models.Index(fields=["address", "created_at"]),
        ]

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M:%S}"
