from django.core.exceptions import ImproperlyConfigured

from .. import filters
from .serializers import ChoiceSerializer


class BaseChoiceFilter(filters.FilterSet):
    """Base FilterSet used for ``GET ?for=options`` choice lists.
    Supports hydrating selected combobox values via repeated ``values``
    query params (``values=1&values=2``). Missing ids are omitted from the
    result instead of raising a validation error.
    """

    values = filters.CharFilter(method="filter_values")

    def filter_values(self, queryset, name, value):
        pk_list: list = self.request.query_params.getlist(name)
        if not pk_list:
            return queryset
        return queryset.filter(pk__in=pk_list)


class ChoiceListModelMixin:
    """Serve compact choice options from a model viewset.
    When the client sends ``GET ?for=options``:
    - Uses :attr:`choice_serializer_class` (default ``ChoiceSerializer``).
    - Swaps in :attr:`choice_filterset_class` for the ``values`` hydrate filter.
    - Prefers rows with a boolean ``default`` field when present.
    Viewsets that include this mixin **must** list
    ``ChoiceModelPermissions`` in ``permission_classes`` (hard requirement).
    Typical setups:
    - Public options: ``[ChoiceModelPermissions]``
    - Authentication required for reading options:
      - ``[permissions.IsAuthenticated, permissions.ChoiceModelPermissions]``
      - ``[permissions.permissions_class("view_*"), permissions.ChoiceModelPermissions]``
    """

    choice_serializer_class = ChoiceSerializer
    choice_filterset_class = BaseChoiceFilter

    def _is_choices_read_request(self):
        """Return whether this is a ``GET ?for=options`` request."""
        return self.request.query_params.get("for") == "options" and self.request.method == "GET"

    def get_permissions(self):
        """Ensure ``ChoiceModelPermissions`` is present for ``GET ?for=options``."""
        from .. import permissions

        if getattr(self, "swagger_fake_view", False):
            return super().get_permissions()
        if self._is_choices_read_request() and permissions.ChoiceModelPermissions not in (
            self.permission_classes or []
        ):
            raise ImproperlyConfigured(
                "ChoiceModelPermissions must be in the permission_classes list when using ChoiceListModelMixin"
            )
        return super().get_permissions()

    def get_serializer_class(self):
        if self._is_choices_read_request():
            return self.choice_serializer_class
        return super().get_serializer_class()

    def filter_queryset(self, queryset):
        is_choices_list_request = self._is_choices_read_request()
        if not is_choices_list_request:
            return super().filter_queryset(queryset)
        original_filterset_class = getattr(self, "filterset_class", None)
        self.filterset_class = self.choice_filterset_class
        original_ordering = getattr(self, "ordering", [])
        if _has_default_boolean_field(queryset.model):
            ordering = [original_ordering] if isinstance(original_ordering, str) else original_ordering
            self.ordering = ["-default", *ordering]
        try:
            return super().filter_queryset(queryset)
        finally:
            self.ordering = original_ordering
            self.filterset_class = original_filterset_class


def _has_default_boolean_field(model):
    """Return True if ``model`` has a boolean field/annotation named ``default``."""
    return any(
        field.name == "default" and field.get_internal_type() == "BooleanField" for field in model._meta.get_fields()
    )
