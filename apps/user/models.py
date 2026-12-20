from django.contrib.auth.hashers import acheck_password, check_password
from django.contrib.auth.models import AbstractUser
from django.contrib.auth.models import UserManager as BaseUserManager
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.utils.translation import gettext_lazy as _
from extensions import models
from extensions.audit import SystemActor
from extensions.models import expressions

_SYS_CREATE_SUPERUSER = SystemActor("user", "create-superuser")
_SYS_UPGRADE_PASSWORD = SystemActor("user", "upgrade-password")


class _UserManager(models.SoftDeleteAuditableManager, BaseUserManager):
    def get_by_natural_key(self, username):
        # ``objects`` is unfiltered; login must not resolve soft-deleted rows.
        return self.alive().get(**{self.model.USERNAME_FIELD: username})

    def _create_user(self, username, email, password, **extra_fields):
        performed_by = extra_fields.pop("performed_by", None)
        user = self._create_user_object(username, email, password, **extra_fields)
        user.save(performed_by=performed_by, using=self._db)
        return user

    async def _acreate_user(self, username, email, password, **extra_fields):
        performed_by = extra_fields.pop("performed_by", None)
        user = self._create_user_object(username, email, password, **extra_fields)
        await user.asave(performed_by=performed_by, using=self._db)
        return user

    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault("performed_by", _SYS_CREATE_SUPERUSER)
        return super().create_superuser(username, email, password, **extra_fields)

    async def acreate_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault("performed_by", _SYS_CREATE_SUPERUSER)
        return await super().acreate_superuser(username, email, password, **extra_fields)


class User(models.SoftDeleteAuditableModel, AbstractUser):
    objects = _UserManager()

    # AbstractUser.username is unique for every row. Active accounts keep that
    # rule through a partial unique constraint; a soft-deleted row may share
    # its username with a new account.
    username = models.CharField(
        _("username"),
        max_length=150,
        unique=False,
        help_text=_("Required. 150 characters or fewer. Letters, digits and @/./+/-/_ only."),
        validators=[UnicodeUsernameValidator()],
        error_messages={
            "unique": _("A user with that username already exists."),
        },
    )

    avatar = models.ForeignKey(
        "attachment.FileAsset",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    AVATAR_IS_PUBLIC = True
    department = models.ForeignKey(
        "department.Department",
        blank=True,
        on_delete=models.PROTECT,
        related_name="users",
    )
    preferences = models.JSONField(default=dict)

    class Meta(AbstractUser.Meta):
        abstract = False
        swappable = "AUTH_USER_MODEL"
        db_table = "app_user"
        constraints = [
            models.UniqueConstraint(
                fields=["username"],
                condition=expressions.Q(is_deleted=False),
                name="uq_user_username_when_active",
                violation_error_message=_("A user with that username already exists."),
            ),
            models.UniqueConstraint(
                expressions.Lower("email"),
                condition=expressions.Q(is_deleted=False) & ~expressions.Q(email=""),
                name="uq_user_email_ci_when_set",
            ),
            models.UniqueConstraint(
            fields=["avatar"],
            condition=expressions.Q(avatar__isnull=False),
            name="uq_user_avatar",
            ),
        ]

    def check_password(self, raw_password):
        def setter(raw_password):
            self.set_password(raw_password)
            # Password hash upgrades shouldn't be considered password changes.
            self._password = None
            self.save(update_fields=["password"], performed_by=_SYS_UPGRADE_PASSWORD)

        return check_password(raw_password, self.password, setter)

    async def acheck_password(self, raw_password):
        async def setter(raw_password):
            self.set_password(raw_password)
            # Password hash upgrades shouldn't be considered password changes.
            self._password = None
            await self.asave(update_fields=["password"], performed_by=_SYS_UPGRADE_PASSWORD)

        return await acheck_password(raw_password, self.password, setter)

    def __str__(self) -> str:
        full_name = self.get_full_name()
        if full_name:
            return f"{full_name} ({self.username})"
        return self.username
