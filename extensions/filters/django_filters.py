from typing import override

from djangorestframework_camel_case.util import underscoreize

import django_filters.rest_framework as filters
from django_filters import utils


class DjangoFilterBackend(filters.DjangoFilterBackend):
    @override
    def get_filterset_kwargs(self, request, queryset, view):
        return {
            "data": underscoreize(request.query_params),
            "queryset": queryset,
            "request": request,
        }

    @override
    def filter_queryset(self, request, queryset, view):
        filterset = self.get_filterset(request, queryset, view)
        if filterset is None:
            return queryset
        if filterset.is_valid():
            view_filters = getattr(view, "filters", {})
            view_filters.update(filterset.form.cleaned_data)
            setattr(view, "filters", view_filters)
        elif self.raise_exception:
            raise utils.translate_validation(filterset.errors)
        return filterset.qs
