import logging

from django.db import transaction

from apps.identity import defaults
from apps.identity.models import Group, Permission
from extensions.models import expressions

logger = logging.getLogger(__name__)


def _resolve_permissions_by_codenames(codenames: frozenset[str]) -> dict[str, int]:
    """Map ``app_label.codename`` to permission pk, skipping the unresolvable ones."""
    if not codenames:
        return {}
    query = expressions.Q()
    for qualified in codenames:
        app_label, codename = qualified.split(".", 1)
        query |= expressions.Q(content_type__app_label=app_label, codename=codename)

    rows = Permission.objects.filter(query).values("pk", "codename", "content_type__app_label")
    by_qualified = {
        f"{row['content_type__app_label']}.{row['codename']}": row["pk"] for row in rows
    }
    missing = codenames - by_qualified.keys()
    if missing:
        logger.warning(
            "Skipping permissions that do not exist (app not installed, or codename typo): %s",
            ", ".join(sorted(missing)),
        )
    return by_qualified


def _ensure_permissions() -> None:
    """Ensure app's permissions are created even before they get installed.

    ``post_migrate`` creates an app's permissions in that app's own send, in
    ``INSTALLED_APPS`` order, so permission bootstrap that runs earlier sees a partial
    set. Creating them here removes that dependency on app order. Idempotent: the
    rows that already exist are skipped.
    """
    from django.apps import apps as django_apps
    from django.contrib.auth.management import create_permissions

    for app_config in django_apps.get_app_configs():
        create_permissions(app_config, verbosity=0, interactive=False)


def ensure_default_groups() -> None:
    _ensure_permissions()

    all_codenames = frozenset(
        codename for spec in defaults.DEFAULT_GROUPS.values() for codename in spec.permissions
    )
    permission_codename_map = _resolve_permissions_by_codenames(all_codenames)

    with transaction.atomic():
        for name, spec in defaults.DEFAULT_GROUPS.items():
            existing = Group.objects.filter(pk=spec.pk).first()
            if existing is not None:
                if existing.name != name:
                    continue
                group = existing
            else:
                group = Group.objects.create(pk=spec.pk, name=name)

            group.permissions.set(
                permission_codename_map[qualified]
                for qualified in spec.permissions
                if qualified in permission_codename_map
            )
