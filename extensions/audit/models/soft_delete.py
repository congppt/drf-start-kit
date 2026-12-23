"""Soft delete — Spring ``@SQLDelete`` style.

``objects`` returns every row (including soft-deleted) so shared policies / FK
checks see the truth. List/retrieve APIs opt into ``.alive()``. Soft-delete and
restore persist only delete columns via ``QuerySet.update`` — never through
``AuditableModel.save`` / last-modified stamping.
"""

from collections.abc import Iterable

from django.db import models
from django.db.models import manager
from extensions.models.fields import DateTimeField
from extensions import time

from .actors import (
    PerformedBy,
    actor_name_expression,
    extract_actor_identifier,
    require_allowed_fields,
    resolve_performed_by,
)
from .auditable import ACTOR_FIELDS as AUDITABLE_ACTOR_FIELDS
from .auditable import AuditableModel, AuditableQuerySet

ACTOR_FIELDS = ("deleted_by",)
SOFT_DELETE_AUDITABLE_ACTOR_FIELDS = AUDITABLE_ACTOR_FIELDS + ACTOR_FIELDS


class SoftDeleteQuerySet(models.QuerySet):
    def alive(self):
        """Rows that are not soft-deleted (list/retrieve visibility)."""
        return self.filter(is_deleted=False)

    def dead(self):
        """Soft-deleted rows only."""
        return self.filter(is_deleted=True)

    def _soft_delete_update(self, **kwargs):
        """Always ``models.QuerySet.update`` — never ``AuditableQuerySet.update`` via MRO."""
        return models.QuerySet.update(self, **kwargs)

    def delete(self, performed_by: PerformedBy | None = None):
        actor = resolve_performed_by(performed_by)
        return self._soft_delete_update(
            is_deleted=True,
            deleted_at=time.now(),
            deleted_by=extract_actor_identifier(actor),
        )

    def restore(self):
        return self._soft_delete_update(is_deleted=False, deleted_at=None, deleted_by=None)

    def annotate_actors(
        self,
        fields: Iterable[str] = ACTOR_FIELDS,
        suffix: str = "_name",
    ):
        selected = require_allowed_fields(fields, ACTOR_FIELDS)
        return self.annotate(**{f"{field}{suffix}": actor_name_expression(field) for field in selected})


class SoftDeleteManager(manager.BaseManager.from_queryset(SoftDeleteQuerySet)):
    """Default manager: unfiltered. Use ``.alive()`` / ``.dead()`` at the read edge."""


class SoftDeleteModel(models.Model):
    """Soft delete columns. ``objects`` includes deleted rows; call ``.alive()`` for API lists."""

    objects = SoftDeleteManager()
    # Alias kept for call sites that meant "unfiltered"; same as ``objects`` now.
    all_objects = SoftDeleteManager()

    is_deleted = models.BooleanField(default=False, db_index=True)
    deleted_at = DateTimeField(null=True)
    deleted_by = models.CharField(max_length=150, null=True)

    class Meta:
        abstract = True

    def delete(self, *args, **kwargs):
        # Django Model.delete accepts using=/keep_parents=; ignore for soft-delete UPDATE.
        kwargs.pop("using", None)
        kwargs.pop("keep_parents", None)
        actor = resolve_performed_by(kwargs.pop("performed_by", None))
        if kwargs:
            raise TypeError(f"SoftDeleteModel.delete() got unexpected keyword arguments: {sorted(kwargs)}")

        timestamp = time.now()
        identifier = extract_actor_identifier(actor)
        type(self).objects.filter(pk=self.pk)._soft_delete_update(
            is_deleted=True,
            deleted_at=timestamp,
            deleted_by=identifier,
        )
        self.is_deleted = True
        self.deleted_at = timestamp
        self.deleted_by = identifier

    def restore(self):
        type(self).objects.filter(pk=self.pk)._soft_delete_update(
            is_deleted=False,
            deleted_at=None,
            deleted_by=None,
        )
        self.is_deleted = False
        self.deleted_at = None
        self.deleted_by = None


class SoftDeleteAuditableQuerySet(SoftDeleteQuerySet, AuditableQuerySet):
    def annotate_actors(
        self,
        fields: Iterable[str] = SOFT_DELETE_AUDITABLE_ACTOR_FIELDS,
        suffix: str = "_name",
    ):
        selected = require_allowed_fields(fields, SOFT_DELETE_AUDITABLE_ACTOR_FIELDS)
        return self.annotate(**{f"{field}{suffix}": actor_name_expression(field) for field in selected})


class SoftDeleteAuditableManager(manager.BaseManager.from_queryset(SoftDeleteAuditableQuerySet)):
    """Unfiltered default manager (stamps + soft-delete helpers)."""


class SoftDeleteAuditableModel(SoftDeleteModel, AuditableModel):
    """Stamp columns + soft delete. Composition only — no cross-concern overrides."""

    objects = SoftDeleteAuditableManager()
    all_objects = SoftDeleteAuditableManager()

    class Meta:
        abstract = True
