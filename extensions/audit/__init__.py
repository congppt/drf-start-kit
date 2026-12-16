"""Auditable model stack (actor columns, soft delete, DRF helpers).

Import models via ``extensions.models``, serializers via
``extensions.serializers``, mixins via ``extensions.mixins``, and the
viewset via ``extensions.viewsets``. ``annotate_audit_actors`` lives here::

    from extensions.audit.services import annotate_audit_actors
"""
