import env
from unittest import mock

from apps.attachment.models import FileAsset, UploadStatus
from apps.identity.defaults import ADMIN_GROUP_NAME, MEMBER_GROUP_NAME, default_group_pk
from apps.identity.models import Group
from django.test import TestCase
from extensions.audit import SystemActor
from extensions.audit.context import bind_actor
from extensions.audit.models import extract_actor_identifier

from . import models, serializers, services

_SYS_TEST = SystemActor("test", "user-tests")


class RootUserBootstrapTests(TestCase):
    def test_root_user_is_created(self):
        user = services.ensure_root_user()

        self.assertEqual(user.username, env.ROOT_USERNAME)
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.is_active)

    def test_root_user_joins_admin_group(self):
        user = services.ensure_root_user()

        self.assertTrue(user.groups.filter(pk=default_group_pk(ADMIN_GROUP_NAME)).exists())

    def test_bootstrap_is_idempotent(self):
        services.ensure_root_user()
        user = services.ensure_root_user()

        self.assertEqual(models.User.all_objects.filter(username=env.ROOT_USERNAME).count(), 1)
        self.assertEqual(user.groups.count(), 1)

    def test_deactivated_root_user_is_reactivated(self):
        services.ensure_root_user()
        models.User.objects.filter(username=env.ROOT_USERNAME).update(
            is_active=False,
            performed_by=_SYS_TEST,
        )

        user = services.ensure_root_user()

        self.assertTrue(user.is_active)

    def test_deleted_root_user_is_restored(self):
        services.ensure_root_user()
        models.User.objects.filter(username=env.ROOT_USERNAME).delete(performed_by=_SYS_TEST)

        user = services.ensure_root_user()

        self.assertFalse(user.is_deleted)


class UserAvatarTests(TestCase):
    def setUp(self):
        self.user = self.create_user_with_avatar()

    def create_user_with_avatar(self) -> models.User:
        with bind_actor(_SYS_TEST):
            user = models.User.objects.create_user(username="member", password="Str0ng-Passw0rd!")
        asset = FileAsset.objects.create(
            path="private/avatar.png",
            name="avatar.png",
            content_type="image/png",
            size=10,
            created_by=extract_actor_identifier(_SYS_TEST),
            status=UploadStatus.READY,
        )
        user.avatar = asset
        with bind_actor(_SYS_TEST):
            user.save(update_fields=["avatar"])
        return user

    def test_null_avatar_clears_it(self):
        avatar_pk = self.user.avatar_id

        serializer = serializers.UserSelfUpdateSerializer(self.user, data={"avatar": None}, partial=True)
        self.assertTrue(serializer.is_valid(), serializer.errors)

        with bind_actor(_SYS_TEST):
            serializer.save()

        self.user.refresh_from_db()
        self.assertIsNone(self.user.avatar)
        self.assertFalse(FileAsset.objects.filter(pk=avatar_pk).exists())

    def test_omitted_avatar_keeps_it(self):
        avatar_pk = self.user.avatar_id

        serializer = serializers.UserSelfUpdateSerializer(self.user, data={"first_name": "Renamed"}, partial=True)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        with bind_actor(_SYS_TEST):
            serializer.save()

        self.user.refresh_from_db()
        self.assertEqual(self.user.avatar_id, avatar_pk)

    def test_null_avatar_without_avatar_is_a_noop(self):
        with bind_actor(_SYS_TEST):
            user = models.User.objects.create_user(username="bare", password="Str0ng-Passw0rd!")
        before = models.User.objects.get(pk=user.pk).updated_at

        serializer = serializers.UserSelfUpdateSerializer(user, data={"avatar": None}, partial=True)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        with bind_actor(_SYS_TEST):
            serializer.save()

        self.assertEqual(models.User.objects.get(pk=user.pk).updated_at, before)


    def test_linking_avatar_uses_the_model_visibility_rule(self):
        # ``User.AVATAR_IS_PUBLIC`` is the app's rule about its own field; the
        # service must not take it from the serializer. A mismatch would make
        # ``save_assets`` raise ``AssetNotOwned``.
        with bind_actor(_SYS_TEST):
            user = models.User.objects.create_user(username="bare", password="Str0ng-Passw0rd!")
        asset = FileAsset.objects.create(
            path="private/new.png",
            name="new.png",
            content_type="image/png",
            size=10,
            is_public=models.User.AVATAR_IS_PUBLIC,
            created_by=extract_actor_identifier(_SYS_TEST),
            status=UploadStatus.PENDING,
        )

        with (
            bind_actor(_SYS_TEST),
            mock.patch("apps.user.services.profile.save_assets") as save_assets,
        ):
            services.update_own_profile(user, {"avatar": asset})

        save_assets.assert_called_once_with(
            asset,
            is_public=models.User.AVATAR_IS_PUBLIC,
            performed_by=_SYS_TEST,
        )
        user.refresh_from_db()
        self.assertEqual(user.avatar_id, asset.pk)

    def test_empty_payload_writes_nothing(self):
        before = models.User.objects.get(pk=self.user.pk).updated_at

        with bind_actor(_SYS_TEST):
            services.update_own_profile(self.user, {})

        self.assertEqual(models.User.objects.get(pk=self.user.pk).updated_at, before)


class UserAccountSerializerTests(TestCase):
    def create_payload(self, **overrides) -> dict:
        return {
            "username": "new",
            "password": "Str0ng-Passw0rd!",
            "groups": [],
            **overrides,
        }

    def create_user(self, username: str = "member") -> models.User:
        with bind_actor(_SYS_TEST):
            return models.User.objects.create_user(
                username=username,
                password="Str0ng-Passw0rd!",
            )

    def test_create_requires_password(self):
        payload = self.create_payload()
        payload.pop("password")

        serializer = serializers.UserCreateSerializer(data=payload)

        self.assertFalse(serializer.is_valid())
        self.assertIn("password", serializer.errors)

    def test_create_accepts_minimal_payload(self):
        serializer = serializers.UserCreateSerializer(data=self.create_payload())
        self.assertTrue(serializer.is_valid(), serializer.errors)

        with bind_actor(_SYS_TEST):
            user = serializer.save()

        self.assertEqual(user.username, "new")

    def test_create_sets_groups(self):
        group = Group.objects.get(pk=default_group_pk(MEMBER_GROUP_NAME))
        serializer = serializers.UserCreateSerializer(data=self.create_payload(groups=[group.pk]))
        self.assertTrue(serializer.is_valid(), serializer.errors)

        with bind_actor(_SYS_TEST):
            user = serializer.save()

        self.assertEqual(list(user.groups.all()), [group])

    def test_update_writes_only_submitted_columns(self):
        user = self.create_user()
        before = models.User.objects.get(pk=user.pk).updated_at

        serializer = serializers.UserUpdateSerializer(user, data={}, partial=True)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        with bind_actor(_SYS_TEST):
            serializer.save()

        self.assertEqual(models.User.objects.get(pk=user.pk).updated_at, before)

    def test_update_ignores_soft_delete_columns(self):
        # Soft-delete columns are not part of this API: sending them must not
        # resurrect a deleted account, nor delete a live one.
        user = self.create_user()

        serializer = serializers.UserUpdateSerializer(
            user,
            data={"is_deleted": True, "deleted_at": "2020-01-01T00:00:00Z"},
            partial=True,
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)
        with bind_actor(_SYS_TEST):
            serializer.save()

        user.refresh_from_db()
        self.assertFalse(user.is_deleted)
        self.assertIsNone(user.deleted_at)

    def test_update_without_groups_keeps_them(self):
        group = Group.objects.get(pk=default_group_pk(MEMBER_GROUP_NAME))
        user = self.create_user()
        user.groups.add(group)

        serializer = serializers.UserUpdateSerializer(user, data={"first_name": "Renamed"}, partial=True)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        with bind_actor(_SYS_TEST):
            serializer.save()

        user.refresh_from_db()
        self.assertEqual(user.first_name, "Renamed")
        self.assertEqual(list(user.groups.all()), [group])

    def test_update_with_empty_groups_clears_them(self):
        group = Group.objects.get(pk=default_group_pk(ADMIN_GROUP_NAME))
        user = self.create_user()
        user.groups.add(group)

        serializer = serializers.UserUpdateSerializer(user, data={"groups": []}, partial=True)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        with bind_actor(_SYS_TEST):
            serializer.save()

        self.assertFalse(user.groups.exists())
