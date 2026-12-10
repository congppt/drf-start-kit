import uuid
from typing import Self

from django.db import models
from django.db.models import F, Value
from django.db.models.functions import Concat, Substr


class HierarchyMixin(models.Model):
    uid = models.UUIDField(primary_key=True, default=uuid.uuid7, editable=False)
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

    @staticmethod
    def _path_segment(pk: uuid.UUID) -> str:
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
        self.__class__.objects.filter(path__startswith=old_prefix).exclude(pk=self.pk).update(
            path=Concat(Value(new_prefix), Substr(F("path"), prefix_len + 1)),
        )

    def save(self, *args, **kwargs):
        """Persist the row and keep ``path`` consistent with ``parent``.

        ``uid``'s ``uuid.uuid7`` default assigns ``pk`` in ``__init__``, so
        :meth:`_build_path` is always well-defined. Sync is a single comparison:
        ``expected`` from the current ``parent`` vs ``old_path`` on the instance.

        * **``expected != old_path``** — validate ``parent``, set ``path`` to
          ``expected``, save, then run the descendant ``UPDATE`` only when
          ``old_path`` is non-empty (row already had a stored prefix). An empty
          ``old_path`` means first insert; ``path__startswith='')`` would match every
          row, so reparent is skipped.
        * **Equal** — delegate to :meth:`Model.save` only.
        """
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
