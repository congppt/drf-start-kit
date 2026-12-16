"""Project serializer facade — prefer this over ``rest_framework.serializers``.

Includes custom relations, choice serializers, bulk/hierarchy types, and
presentation ``ValidationError``. Omit Hyperlink / ``ReadOnlyField`` /
``SkipField`` — use ``read_only=True`` on the concrete field instead.

Internal bulk/hierarchy modules import ``extensions.serializers.model`` (and
stock DRF symbols) so this package can re-export them without a cycle.
"""

from rest_framework.fields import (
    BigIntegerField,
    BooleanField,
    CharField,
    ChoiceField,
    DateField,
    DateTimeField,
    DecimalField,
    DictField,
    DurationField,
    EmailField,
    Field,
    FileField,
    FilePathField,
    FloatField,
    HiddenField,
    HStoreField,
    ImageField,
    IntegerField,
    IPAddressField,
    JSONField,
    ListField,
    ModelField,
    MultipleChoiceField,
    RegexField,
    SerializerMethodField,
    SlugField,
    TimeField,
    URLField,
    UUIDField,
)
from rest_framework.relations import StringRelatedField
from rest_framework.serializers import ListSerializer, Serializer

from extensions.exceptions.presentation import ValidationError

from ..bulk_insert.hierarchy.fields import VirtualParentField, parent_lookup_field
from ..bulk_insert.hierarchy.serializers import (
    BatchItemHierarchySerializer,
    BulkInsertHierarchySerializer,
)
from ..bulk_insert.serializers import BulkInsertSerializer
from ..choice import BaseChoiceSerializer, ChoiceSerializer
from ..hierarchy.serializers import HierarchySerializer
from ..relations import ManyRelatedField, PrimaryKeyRelatedField, SlugRelatedField
from .model import ModelSerializer

__all__ = [
    "BaseChoiceSerializer",
    "BatchItemHierarchySerializer",
    "BigIntegerField",
    "BooleanField",
    "BulkInsertHierarchySerializer",
    "BulkInsertSerializer",
    "CharField",
    "ChoiceField",
    "ChoiceSerializer",
    "DateField",
    "DateTimeField",
    "DecimalField",
    "DictField",
    "DurationField",
    "EmailField",
    "Field",
    "FileField",
    "FilePathField",
    "FloatField",
    "HiddenField",
    "HierarchySerializer",
    "HStoreField",
    "ImageField",
    "IntegerField",
    "IPAddressField",
    "JSONField",
    "ListField",
    "ListSerializer",
    "ManyRelatedField",
    "ModelField",
    "ModelSerializer",
    "MultipleChoiceField",
    "PrimaryKeyRelatedField",
    "RegexField",
    "Serializer",
    "SerializerMethodField",
    "SlugField",
    "SlugRelatedField",
    "StringRelatedField",
    "TimeField",
    "URLField",
    "UUIDField",
    "ValidationError",
    "VirtualParentField",
    "parent_lookup_field",
]
