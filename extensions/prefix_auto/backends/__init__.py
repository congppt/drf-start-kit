"""
Per-vendor backend modules for Sequence* fields.

Importing this package:
- sets ``supports_sequence_fields = False`` on Django's base features
- loads each known vendor module (today: postgresql)

Add ``backends/sqlite3.py``, ``backends/oracle.py``, … later the same way:
register that vendor's ``data_types`` / suffix and set
``ThatVendorDatabaseFeatures.supports_sequence_fields = True``.
"""

from __future__ import annotations

from django.db.backends.base.features import BaseDatabaseFeatures
from django.db.backends.base.operations import BaseDatabaseOperations

# Shared validator ranges (ops dict is global across stock backends).
INTEGER_FIELD_RANGES = {
    "SequenceField": BaseDatabaseOperations.integer_field_ranges["PositiveIntegerField"],
    "BigSequenceField": BaseDatabaseOperations.integer_field_ranges["PositiveBigIntegerField"],
    "SmallSequenceField": BaseDatabaseOperations.integer_field_ranges["PositiveSmallIntegerField"],
}

BaseDatabaseFeatures.supports_sequence_fields = False
BaseDatabaseOperations.integer_field_ranges.update(INTEGER_FIELD_RANGES)

# Vendor modules: each enables the feature on its own DatabaseFeatures.
from . import postgresql as postgresql  # noqa: E402

__all__ = ["postgresql"]
