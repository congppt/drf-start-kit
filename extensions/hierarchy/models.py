from typing import Self, override

from django.core import checks
from django.db import models
from django.db.models import F, Value
from django.db.models.functions import Concat, Substr


class HierarchyMixin(models.Model):
    """Adjacency list (``parent``) plus a materialized ``path``.

    Behavior only — the concrete model declares its own primary key, so the
    single-PK rule stays with the model (no inherited field to remove). The PK
    must be set before ``save()``, because ``path`` embeds it: give the PK a
    default (e.g. ``uuid.uuid7``) or take it from the payload.
    """

    path = models.CharField(db_index=True, max_length=2048)
    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="children",
    )

    class Meta:
        abstract = True

    @classmethod
    def _check_hierarchy_primary_key(cls) -> list[checks.Error]:
        if isinstance(cls._meta.pk, models.AutoField):
            return [
                checks.Error(
                    "HierarchyMixin paths embed the primary key, so it must exist "
                    "before INSERT. Declare a primary key field instead of relying "
                    "on the implicit AutoField.",
                    obj=cls,
                    id="hierarchy.E001",
                )
            ]
        return []

    @classmethod
    @override
    def check(cls, **kwargs):
        return [*super().check(**kwargs), *cls._check_hierarchy_primary_key()]

    @staticmethod
    def _path_segment(pk: object) -> str:
        return str(pk)

    def _build_path(self, parent: Self | None) -> str:
        segment = self._path_segment(self.pk)
        if parent is None:
            return f"/{segment}/"
        return f"{parent.path}{segment}/"

    def _validate_parent(self, parent: Self | None) -> None:
        if parent is None:
            return
        if parent.pk == self.pk:
            raise ValueError("A node cannot be its own parent.")
        if self.path and parent.path.startswith(self.path):
            raise ValueError("A node cannot be moved under its own descendant.")

    def set_parent(self, parent: Self | None) -> None:
        self._validate_parent(parent)
        old_path = self.path
        self.parent = parent
        new_path = self._build_path(parent)
        if new_path == old_path:
            return
        self.path = new_path
        if old_path:
            self._reparent_descendant_paths(old_path, new_path)

    def _reparent_descendant_paths(self, old_prefix: str, new_prefix: str) -> None:
        if old_prefix == new_prefix:
            return
        prefix_len = len(old_prefix)
        self.__class__._default_manager.filter(path__startswith=old_prefix).exclude(pk=self.pk).update(
            path=Concat(Value(new_prefix), Substr(F("path"), prefix_len + 1)),
        )

    @override
    def save(self, *args, **kwargs):
        """Persist the row and keep ``path`` consistent with ``parent``.

        A PK is required up front: :meth:`_build_path` embeds it, so an unset PK
        would store ``/None/``. Sync is a single comparison — ``expected`` from
        the current ``parent`` vs ``old_path`` on the instance:

        * **``expected != old_path``** — validate ``parent``, set ``path`` to
          ``expected``, save, then run the descendant ``UPDATE`` only when
          ``old_path`` is non-empty (row already had a stored prefix). An empty
          ``old_path`` means first insert; ``path__startswith='')`` would match
          every row, so reparent is skipped.
        * **Equal** — delegate to :meth:`Model.save` only.
        """
        if self.pk is None:
            raise ValueError(
                f"{type(self).__name__} needs a primary key before save: hierarchy "
                "paths embed it. Declare the PK with a default or set it from the payload."
            )

        expected = self._build_path(self.parent)
        old_path = self.path
        if expected == old_path:
            super().save(*args, **kwargs)
            return

        self._validate_parent(self.parent)
        self.path = expected
        super().save(*args, **kwargs)
        if old_path:
            self._reparent_descendant_paths(old_path, expected)
