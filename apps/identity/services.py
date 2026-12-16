from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from apps.identity import defaults
from apps.identity.models import Group, Permission
from apps.user.models import User
from django.db import transaction
from extensions.models import expressions


def _permission_pks_by_qualified_codename(codenames: frozenset[str]) -> dict[str, int]:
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
        qualified = next(iter(sorted(missing)))
        app_label, codename = qualified.split(".", 1)
        raise Permission.DoesNotExist(
            f"Permission matching query does not exist (app_label={app_label!r}, codename={codename!r})."
        )
    return by_qualified


def ensure_default_groups() -> None:
    all_codenames = frozenset(
        codename for spec in defaults.DEFAULT_GROUPS.values() for codename in spec.permissions
    )
    permission_pk_by_codename = _permission_pks_by_qualified_codename(all_codenames)

    with transaction.atomic():
        for name, spec in defaults.DEFAULT_GROUPS.items():
            existing = Group.objects.filter(pk=spec.pk).first()
            if existing is not None:
                if existing.name != name:
                    continue
                group = existing
            else:
                group = Group.objects.create(pk=spec.pk, name=name)

            group.permissions.set(permission_pk_by_codename[qualified] for qualified in spec.permissions)


def blacklist_outstanding_refresh_tokens(user: User) -> None:
    BlacklistedToken.objects.bulk_create(
        [
            BlacklistedToken(token_id=token_id)
            for token_id in OutstandingToken.objects.filter(user=user).values_list("pk", flat=True)
        ],
        ignore_conflicts=True,
    )