import env
from django.test import TestCase
from extensions.audit import SystemActor
from extensions.audit.context import bind_actor

from . import models, serializers, services

_SYS_TEST = SystemActor("test", "user-tests")


class RootUserDepartmentTests(TestCase):
    def test_root_user_is_attached_to_root_department(self):
        user = services.ensure_root_user()

        self.assertEqual(user.username, env.ROOT_USERNAME)
        self.assertEqual(user.department.code, "ROOT")

    def test_existing_root_user_is_re_attached_to_root(self):
        from apps.department.models import Department

        user = services.ensure_root_user()
        elsewhere = Department.objects.create(code="ELSEWHERE", name="Elsewhere")
        models.User.all_objects.filter(pk=user.pk).update(
            department=elsewhere,
            performed_by=SystemActor("test", "move"),
        )

        again = services.ensure_root_user()

        again.refresh_from_db()
        self.assertEqual(again.department.code, "ROOT")

    def test_department_protects_its_users(self):
        from django.db.models.deletion import ProtectedError

        from apps.department.models import Department

        user = services.ensure_root_user()
        with self.assertRaises(ProtectedError):
            Department.objects.get(pk="ROOT").delete()
        self.assertTrue(models.User.all_objects.filter(pk=user.pk).exists())


class UserDepartmentSerializerTests(TestCase):
    def setUp(self):
        from apps.department.models import Department, DepartmentStatus

        self.department = Department.objects.create(code="ACTIVE", name="Active")
        self.inactive = Department.objects.create(code="OFF", name="Off")
        Department.objects.filter(pk=self.inactive.pk).update(status=DepartmentStatus.INACTIVE)

    def create_payload(self, **overrides) -> dict:
        return {
            "username": "new",
            "password": "Str0ng-Passw0rd!",
            "groups": [],
            "department": self.department.code,
            **overrides,
        }

    def test_create_requires_department(self):
        payload = self.create_payload()
        payload.pop("department")

        serializer = serializers.UserCreateSerializer(data=payload)

        self.assertFalse(serializer.is_valid())
        self.assertIn("department", serializer.errors)

    def test_create_rejects_inactive_department(self):
        serializer = serializers.UserCreateSerializer(data=self.create_payload(department=self.inactive.code))

        self.assertFalse(serializer.is_valid())
        self.assertIn("department", serializer.errors)

    def test_create_accepts_active_department(self):
        serializer = serializers.UserCreateSerializer(data=self.create_payload())
        self.assertTrue(serializer.is_valid(), serializer.errors)

        with bind_actor(_SYS_TEST):
            user = serializer.save()
        self.assertEqual(user.department, self.department)

    def test_update_rejects_inactive_department(self):
        with bind_actor(_SYS_TEST):
            user = models.User.objects.create_user(
                username="member",
                password="Str0ng-Passw0rd!",
                department=self.department,
            )

        serializer = serializers.UserUpdateSerializer(user, data={"department": self.inactive.code}, partial=True)

        self.assertFalse(serializer.is_valid())
        self.assertIn("department", serializer.errors)

    def test_update_moves_to_active_department(self):
        from apps.department.models import Department

        target = Department.objects.create(code="TARGET", name="Target")
        with bind_actor(_SYS_TEST):
            user = models.User.objects.create_user(
                username="member",
                password="Str0ng-Passw0rd!",
                department=self.department,
            )

        serializer = serializers.UserUpdateSerializer(user, data={"department": target.code}, partial=True)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        with bind_actor(_SYS_TEST):
            serializer.save()

        user.refresh_from_db()
        self.assertEqual(user.department, target)


class UserAuthenticationRuleTests(TestCase):
    def setUp(self):
        from apps.department.models import Department

        self.department = Department.objects.create(code="ACTIVE", name="Active")
        with bind_actor(_SYS_TEST):
            self.user = models.User.objects.create_user(
                username="member",
                password="Str0ng-Passw0rd!",
                department=self.department,
            )

    def test_active_user_in_active_department_can_authenticate(self):
        from .authentication import user_can_authenticate

        self.assertTrue(user_can_authenticate(self.user))

    def test_user_in_inactive_department_cannot_authenticate(self):
        from apps.department.models import Department, DepartmentStatus

        from .authentication import user_can_authenticate

        Department.objects.filter(pk=self.department.pk).update(status=DepartmentStatus.INACTIVE)
        self.user.refresh_from_db()

        self.assertFalse(user_can_authenticate(self.user))

    def test_inactive_user_cannot_authenticate(self):
        from .authentication import user_can_authenticate

        models.User.objects.filter(pk=self.user.pk).update(is_active=False, performed_by=_SYS_TEST)
        self.user.refresh_from_db()

        self.assertFalse(user_can_authenticate(self.user))

    def test_deleted_user_cannot_authenticate(self):
        from .authentication import user_can_authenticate

        self.assertFalse(user_can_authenticate(None))
