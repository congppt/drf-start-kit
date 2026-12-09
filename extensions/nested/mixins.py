"""Viewset mixin for nested parent lookups."""

from __future__ import annotations

import uuid

from django.core.exceptions import ValidationError
from django.http import Http404

from .routers import PARENT_LOOKUP_KWARG_PREFIX


class NestedViewSetMixin:
    def get_queryset(self):
        return self.filter_queryset_by_parents_lookups(super().get_queryset())

    def filter_queryset_by_parents_lookups(self, queryset):
        parents_query_dict = self.get_parents_query_dict()
        if not parents_query_dict:
            return queryset
        try:
            return queryset.filter(**self._coerce_parent_lookups(parents_query_dict))
        except (ValueError, ValidationError):
            raise Http404 from None

    @staticmethod
    def _coerce_parent_lookups(parents_query_dict):
        cleaned_dict = {}
        for key, value in parents_query_dict.items():
            if key.lower().endswith("uid"):
                try:
                    cleaned_dict[key] = uuid.UUID(str(value))
                    continue
                except ValueError:
                    pass
            cleaned_dict[key] = value
        return cleaned_dict

    def get_parents_query_dict(self):
        result = {}
        for kwarg_name, kwarg_value in self.kwargs.items():
            if not kwarg_name.startswith(PARENT_LOOKUP_KWARG_PREFIX):
                continue
            query_lookup = kwarg_name.removeprefix(PARENT_LOOKUP_KWARG_PREFIX)
            result[query_lookup] = kwarg_value
        return result