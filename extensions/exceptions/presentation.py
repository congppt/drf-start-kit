"""Presentation-layer exceptions (serializers / views).

Almost all other DRF HTTP exceptions (``NotAuthenticated``, ``PermissionDenied``,
``NotFound``, throttle, …) are raised by the framework / auth / permissions
stack — do not re-raise them by hand. Business rules use :mod:`.application`.

::

    from extensions.exceptions.presentation import ValidationError
    # or: from extensions.serializers import ValidationError
"""

from rest_framework.exceptions import ValidationError

__all__ = ["ValidationError"]
