"""Generated display codes from a sequence source (cf. Django GeneratedField module)."""

from __future__ import annotations

from typing import override

from django.core import checks
from django.core.exceptions import FieldDoesNotExist
from django.db import models
from django.db.models import IntegerField, Value
from django.db.models.functions import Cast, Concat, Greatest, Length, LPad

from .sequence import SequenceFieldMixin

__all__ = ["PrefixedSequenceField"]

# Longest decimal string for positive bigint-scale values in generated SQL.
_MAX_NUMERIC_CHARS = 20

_AUTO_FIELD_TYPES = (
    models.AutoField,
    models.BigAutoField,
    models.SmallAutoField,
)


class PrefixedSequenceField(models.GeneratedField):
    """
    Stored {prefix}{n} with zero-pad to at least min_width (no truncation if longer).

    Put separators in prefix (e.g. "TC-"). Always CharField, db_persist=True, editable=False.
    sequence_field defaults to "pk".
    """

    def __init__(
        self,
        *,
        prefix: str,
        min_width: int,
        sequence_field: str = "pk",
        **kwargs,
    ):
        if min_width < 1:
            raise ValueError("min_width must be at least 1")
        for fixed_kw in ("db_persist", "editable", "output_field"):
            if fixed_kw in kwargs:
                raise TypeError(f"PrefixedSequenceField does not accept {fixed_kw}=; it is fixed on this field type.")
        self.sequence_field = sequence_field
        self.prefix = prefix
        self.min_width = min_width
        output_field = models.CharField(max_length=len(prefix) + _MAX_NUMERIC_CHARS)
        seq_cast_expr = Cast(
            self.sequence_field,
            output_field=models.CharField(max_length=_MAX_NUMERIC_CHARS),
        )
        expression = Concat(
            models.Value(self.prefix),
            LPad(
                seq_cast_expr,
                Greatest(
                    Value(self.min_width, output_field=IntegerField()),
                    Length(seq_cast_expr),
                    output_field=IntegerField(),
                ),
                models.Value("0"),
                output_field=models.CharField(max_length=_MAX_NUMERIC_CHARS),
            ),
            output_field=output_field,
        )
        super().__init__(
            expression=expression,
            output_field=output_field,
            db_persist=True,
            editable=False,
            **kwargs,
        )

    @override
    def check(self, **kwargs):
        """Run GeneratedField checks plus sequence_field existence/type."""
        return [
            *super().check(**kwargs),
            *self._check_sequence_field(),
        ]

    def _check_sequence_field(self):
        """Ensure sequence_field names an AutoField or Sequence*Field on this model."""
        try:
            if self.sequence_field == "pk":
                source = self.model._meta.pk
                if source is None:
                    return [
                        checks.Error(
                            f"{self.model._meta.label} has no primary key for sequence_field='pk'.",
                            obj=self,
                            id="sequence.E002",
                        )
                    ]
            else:
                source = self.model._meta.get_field(self.sequence_field)
        except FieldDoesNotExist:
            return [
                checks.Error(
                    f"sequence_field '{self.sequence_field}' does not exist on model "
                    f"'{self.model._meta.label}'.",
                    obj=self,
                    id="sequence.E002",
                )
            ]
        if isinstance(source, _AUTO_FIELD_TYPES) or isinstance(source, SequenceFieldMixin):
            return []
        return [
            checks.Error(
                f"sequence_field '{self.sequence_field}' must be an AutoField family field "
                f"or a Sequence*Field (got {source.__class__.__name__}).",
                obj=self,
                id="sequence.E003",
            )
        ]

    @override
    def deconstruct(self):
        """Serialize prefix, min_width, and sequence_field for migrations."""
        name, path, args, kwargs = super().deconstruct()
        kwargs["prefix"] = self.prefix
        kwargs["min_width"] = self.min_width
        kwargs["sequence_field"] = self.sequence_field
        return name, path, args, kwargs
