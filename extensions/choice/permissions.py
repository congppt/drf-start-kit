from extensions.permissions.django_strict import StrictDjangoModelPermissions

from .mixins import ChoiceListModelMixin


class ChoiceModelPermissions(StrictDjangoModelPermissions):
    """
    `StrictDjangoModelPermissions`, except `GET ?for=options`.

    Can only be used for viewsets that extend `ChoiceListModelMixin` to avoid sensitive data exposure.
    """

    def has_permission(self, request, view):
        if (
            request.method == "GET"
            and isinstance(view, ChoiceListModelMixin)
            and request.query_params.get("for") == "options"
        ):
            return True
        return super().has_permission(request, view)