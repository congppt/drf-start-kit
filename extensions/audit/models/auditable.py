from collections.abc import Iterable

from django.db import models
from django.db.models import manager

from extensions.models.fields import DateTimeField

from .actors import (
    actor_name_expression,
    extract_actor_identifier,
    require_allowed_fields,
    resolve_performed_by,
)

ACTOR_FIELDS = ("created_by", "updated_by")


class AuditableQuerySet(models.QuerySet):
    def update(self, **kwargs):
        actor = resolve_performed_by(kwargs.pop("performed_by", None))
        return super().update(updated_by=extract_actor_identifier(actor), **kwargs)

    def bulk_update(self, objs, fields, *args, **kwargs):
        actor = resolve_performed_by(kwargs.pop("performed_by", None))
        field_names = list(fields)
        if "updated_by" not in field_names:
            field_names.append("updated_by")
        identifier = extract_actor_identifier(actor)
        for obj in objs:
            obj.updated_by = identifier
        return models.QuerySet(model=self.model, using=self._db, hints=self._hints).bulk_update(
            objs, field_names, *args, **kwargs
        )

    def create(self, *args, **kwargs):
        actor = resolve_performed_by(kwargs.pop("performed_by", None))
        reverse_one_to_one_fields = frozenset(kwargs).intersection(self.model._meta._reverse_one_to_one_field_names)
        if reverse_one_to_one_fields:
            raise ValueError(
                "The following fields do not exist in this model: %s" % ", ".join(reverse_one_to_one_fields)
            )

        obj = self.model(**kwargs)
        self._for_write = True
        obj.save(performed_by=actor, force_insert=True, using=self.db)
        return obj

    def bulk_create(self, *args, **kwargs):
        actor = resolve_performed_by(kwargs.pop("performed_by", None))
        for obj in args[0]:
            obj.created_by = extract_actor_identifier(actor)
            obj.updated_by = obj.created_by
        return super().bulk_create(*args, **kwargs)

    def annotate_actors(
        self,
        fields: Iterable[str] = ACTOR_FIELDS,
        suffix: str = "_name",
    ):
        """
        Annotate each audit actor id with a readable name (``created_by`` →
        ``created_by_name``). Opt-in — call when the response needs display names.
        """
        selected = require_allowed_fields(fields, ACTOR_FIELDS)
        return self.annotate(**{f"{field}{suffix}": actor_name_expression(field) for field in selected})


class AuditableManager(manager.BaseManager.from_queryset(AuditableQuerySet)):
    pass


class AuditableModel(models.Model):
    """Row stamps: ``created_*`` / ``updated_*``. Soft delete is ``SoftDeleteModel``."""

    objects = AuditableManager()

    created_at = DateTimeField(auto_now_add=True)
    created_by = models.CharField(max_length=150, null=True)
    updated_at = DateTimeField(auto_now=True)
    updated_by = models.CharField(max_length=150, null=True)

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        actor = resolve_performed_by(kwargs.pop("performed_by", None))
        identifier = extract_actor_identifier(actor)
        created_by_set = not self.created_by
        if created_by_set:
            self.created_by = identifier
        self.updated_by = identifier

        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            fields = set(update_fields)
            if created_by_set:
                fields.add("created_by")
            fields.add("updated_by")
            fields.add("updated_at")
            kwargs["update_fields"] = list(fields)

        return super().save(*args, **kwargs)
