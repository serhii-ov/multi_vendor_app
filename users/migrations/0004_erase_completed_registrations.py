from django.db import migrations


def erase(apps, schema_editor):
    """Completed sign-ups kept a copy of the user's data. New ones are erased on completion."""
    apps.get_model("users", "PendingRegistration").objects.filter(status="completed").update(
        email="", phone_number="", first_name="", last_name="", password="",
        phone_code_hash="", email_token_hash="",
    )


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0003_sessions_and_login_attempts"),
    ]

    operations = [
        migrations.RunPython(erase, migrations.RunPython.noop),
    ]
