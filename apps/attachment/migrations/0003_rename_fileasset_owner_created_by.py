from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("attachment", "0002_fileasset_char_pk"),
    ]

    operations = [
        migrations.RenameField(
            model_name="fileasset",
            old_name="owner",
            new_name="created_by",
        ),
    ]
