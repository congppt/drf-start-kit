import os

from django.db import migrations, models


def _storage_prefix(env_name: str, default: str) -> str:
    value = (os.getenv(env_name) or default).strip().lstrip("/")
    if not value:
        raise EnvironmentError(f"{env_name} must not be empty")
    return value if value.endswith("/") else f"{value}/"


def backfill_paths(apps, schema_editor):
    FileAsset = apps.get_model("attachment", "FileAsset")
    public_prefix = _storage_prefix("STORAGE__PUBLIC_PREFIX", "public/")
    private_prefix = _storage_prefix("STORAGE__PRIVATE_PREFIX", "private/")
    for asset in FileAsset.objects.all().iterator():
        prefix = public_prefix if asset.is_public else private_prefix
        asset.path = f"{prefix}{asset.id}"
        asset.save(update_fields=["path"])


class Migration(migrations.Migration):

    dependencies = [
        ("attachment", "0003_rename_fileasset_owner_created_by"),
    ]

    operations = [
        migrations.AddField(
            model_name="fileasset",
            name="path",
            field=models.CharField(editable=False, max_length=255, null=True),
        ),
        migrations.RunPython(backfill_paths, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="fileasset",
            name="path",
            field=models.CharField(editable=False, max_length=255, unique=True),
        ),
    ]
