import django.contrib.postgres.constraints
from django.db import migrations, models

import bookings.models


def without_break(apps, schema_editor):
    """Services had no breaks when these were booked."""
    apps.get_model("bookings", "Booking").objects.update(blocked_until=models.F("ends_at"))


class Migration(migrations.Migration):

    dependencies = [
        ('bookings', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='booking',
            name='blocked_until',
            field=models.DateTimeField(null=True),
        ),
        migrations.RunPython(without_break, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='booking',
            name='blocked_until',
            field=models.DateTimeField(help_text='The end and the break after it. Nobody else can book the person until then.'),
        ),
        migrations.AddConstraint(
            model_name='booking',
            constraint=models.CheckConstraint(condition=models.Q(('blocked_until__gte', models.F('ends_at'))), name='bookings_blocked_after_end'),
        ),
        migrations.RemoveConstraint(
            model_name='booking',
            name='bookings_no_double_booking',
        ),
        migrations.AddConstraint(
            model_name='booking',
            constraint=django.contrib.postgres.constraints.ExclusionConstraint(condition=models.Q(('status', 'cancelled'), _negated=True), expressions=[('provider', '='), (bookings.models.TsTzRange('starts_at', 'blocked_until'), '&&')], name='bookings_no_double_booking'),
        ),
    ]
