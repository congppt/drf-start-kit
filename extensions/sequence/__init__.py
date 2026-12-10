"""
Prefixed numeric codes stored and generated in PostgreSQL.

App code only needs the field classes::

    from extensions.prefix_auto import (
        BigSequenceField,
        PrefixedSequenceField,
        SequenceField,
        SmallSequenceField,
    )

**Code from the default primary key**::

    class Ticket(models.Model):
        reference = PrefixedSequenceField(prefix="TC-", min_width=4)

``sequence_field`` defaults to ``"pk"`` (AutoField family).

**Separate sequence column** (like AutoField IDENTITY, not required to be PK)::

    class Invoice(models.Model):
        seq = SequenceField()
        reference = PrefixedSequenceField(prefix="INV-", min_width=6, sequence_field="seq")

Only PostgreSQL is registered today (``backends/postgresql.py``).
"""

from .fields import (
    BigSequenceField,
    PrefixedSequenceField,
    SequenceField,
    SmallSequenceField,
)

__all__ = [
    "BigSequenceField",
    "PrefixedSequenceField",
    "SequenceField",
    "SmallSequenceField",
]
