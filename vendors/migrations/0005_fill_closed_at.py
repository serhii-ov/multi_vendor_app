from django.db import migrations
from django.db.models import F


def fill(apps, schema_editor):
    """The last change is the best guess for businesses closed before closed_at existed."""
    apps.get_model("vendors", "Vendor").objects.filter(
        is_active=False, closed_at=None
    ).update(closed_at=F("updated_at"))


class Migration(migrations.Migration):

    dependencies = [
        ("vendors", "0004_vendor_closed_at"),
    ]

    operations = [
        migrations.RunPython(fill, migrations.RunPython.noop),
    ]
