"""Auditable model stack (actor stamps, soft delete, DRF helpers).

Import models via ``extensions.models``, serializers via
``extensions.serializers``, and mixins via ``extensions.mixins``. Actor
context::

    from extensions.audit.context import bind_actor, require_actor

Actor helpers::

    from extensions.audit import (
        PerformedBy,
        SystemActor,
        actor_name_expression,
        extract_actor_identifier,
    )

HTTP requests are bound by ``extensions.audit.middleware.AuditActorMiddleware``
(after authentication sets ``request.user``; also re-exported from
``extensions.middlewares``). Readable actor names::

    User.objects.annotate_actors()

Bases::

    AuditableModel              # created_*/updated_*
    SoftDeleteModel             # is_deleted / deleted_*; objects unfiltered, .alive() for lists
    SoftDeleteAuditableModel    # both (typical domain row)
"""

from .models import PerformedBy, SystemActor, actor_name_expression, extract_actor_identifier

__all__ = [
    "PerformedBy",
    "SystemActor",
    "actor_name_expression",
    "extract_actor_identifier",
]
