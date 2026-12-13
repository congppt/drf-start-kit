"""Non-PK IDENTITY integer fields (cf. Django AutoField / BigAutoField / SmallAutoField)."""

from __future__ import annotations

from typing import override

from django.core import checks
from django.db import connections, models, router

__all__ = ["BigSequenceField", "SequenceField", "SmallSequenceField"]


class SequenceFieldMixin:
    """Like AutoFieldMixin, without primary_key lock or singular auto_field."""

    db_returning = True

    def __init__(self, *args, **kwargs):
        if "unique" in kwargs and kwargs["unique"] is not True:
            raise ValueError(f"{type(self).__name__} requires unique=True (got unique={kwargs['unique']!r}).")
        kwargs["unique"] = True
        kwargs["blank"] = True
        super().__init__(*args, **kwargs)

    def check(self, **kwargs):
        """Run stock field checks plus Sequence* backend support."""
        return [
            *super().check(**kwargs),
            *self._check_sequence_fields_supported(kwargs.get("databases") or []),
        ]

    def _check_sequence_fields_supported(self, databases):
        """Error when the DB lacks supports_sequence_fields (Postgres-only today)."""
        errors = []
        for db in databases:
            if not router.allow_migrate_model(db, self.model):
                continue
            connection = connections[db]
            if (
                self.model._meta.required_db_vendor
                and self.model._meta.required_db_vendor != connection.vendor
            ):
                continue
            if not getattr(connection.features, "supports_sequence_fields", False):
                errors.append(
                    checks.Error(
                        f"{connection.display_name} does not support {type(self).__name__}.",
                        obj=self,
                        id="sequence.E001",
                    )
                )
        return errors

    def deconstruct(self):
        name, path, args, kwargs = super().deconstruct()
        del kwargs["blank"]
        return name, path, args, kwargs

    def validate(self, value, model_instance):
        pass

    def formfield(self, **kwargs):
        return None


class SequenceField(SequenceFieldMixin, models.PositiveIntegerField):
    """Integer IDENTITY column (non-PK)."""

    @override
    def get_internal_type(self):
        return "SequenceField"

    @override
    def rel_db_type(self, connection):
        return models.IntegerField().db_type(connection=connection)


class BigSequenceField(SequenceFieldMixin, models.PositiveBigIntegerField):
    """Bigint IDENTITY column (non-PK)."""

    @override
    def get_internal_type(self):
        return "BigSequenceField"

    @override
    def rel_db_type(self, connection):
        return models.BigIntegerField().db_type(connection=connection)


class SmallSequenceField(SequenceFieldMixin, models.PositiveSmallIntegerField):
    """Smallint IDENTITY column (non-PK)."""

    @override
    def get_internal_type(self):
        return "SmallSequenceField"

    @override
    def rel_db_type(self, connection):
        return models.SmallIntegerField().db_type(connection=connection)
