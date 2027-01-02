from django.db import migrations

# Only to begin with. Administrators change the list in the admin site.
FIRST = {
    "Hair": ["Haircut", "Colouring", "Styling", "Beard and shave"],
    "Nails": ["Manicure", "Pedicure"],
    "Face and body": ["Facial", "Make-up", "Eyebrows and lashes", "Hair removal"],
    "Massage": [],
    "Health": ["Consultation", "Dentist", "Physiotherapy"],
    "Sport and fitness": [],
    "Other": [],
}


def add(apps, schema_editor):
    Category = apps.get_model("categories", "Category")
    for name, subcategories in FIRST.items():
        parent = Category.objects.create(name=name)
        Category.objects.bulk_create(Category(name=sub, parent=parent) for sub in subcategories)


class Migration(migrations.Migration):
    dependencies = [("categories", "0001_initial")]
    operations = [migrations.RunPython(add, migrations.RunPython.noop)]
