from django.db import migrations

FIELDS = ["to", "subject", "body", "expires_at", "attempts", "next_attempt_at", "last_error"]


def move_waiting_emails(apps, schema_editor):
    New = apps.get_model("outbox", "QueuedEmail")
    for old in apps.get_model("bookings", "QueuedEmail").objects.order_by("pk"):
        New.objects.create(**{name: getattr(old, name) for name in FIELDS})


class Migration(migrations.Migration):

    dependencies = [
        ('bookings', '0004_reminders_and_queue'),
        ('outbox', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(move_waiting_emails, migrations.RunPython.noop),
        migrations.DeleteModel(name='QueuedEmail'),
    ]
