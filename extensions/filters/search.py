from __future__ import annotations

from typing import override

from rest_framework import filters
from rest_framework.fields import CharField


class SearchFilter(filters.SearchFilter):
    """Stash cleaned ``?search=`` string into ``view.filters[search_param]``."""

    @override
    def filter_queryset(self, request, queryset, view):
        raw = request.query_params.get(self.search_param, "")
        cleaned = CharField(trim_whitespace=False, allow_blank=True).run_validation(raw)
        view_filters = getattr(view, "filters", {})
        view_filters[self.search_param] = cleaned
        setattr(view, "filters", view_filters)
        return super().filter_queryset(request, queryset, view)
