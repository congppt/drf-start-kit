from unittest import mock

import env
from apps.department.models import Department, DepartmentStatus, Membership
from apps.department.services import ensure_root_membership, open_membership
from apps.department.services.bootstrap import ROOT_CODE
from apps.identity.auth_policy import user_can_authenticate
from apps.user import serializers as user_serializers
from apps.user.models import User
from apps.user.services import ensure_root_user
from django.test import TestCase
from extensions.audit import SystemActor
from extensions.audit.context import bind_actor
from extensions.models.expressions import F

_SYS_TEST = SystemActor("test", "department-tests")


class RootMembershipBootstrapTests(TestCase):
    def close_root_memberships(self) -> User:
        """Simulate a root account with no placement, as on a first deploy.

        ``post_migrate`` already ran while the test database was created, so
        root starts this test with its ROOT membership in place.
        """
        user = ensure_root_user()
        Membership.objects.filter(user=user, is_active=True).update(ended_at=F("started_at"))
        return user

    def test_root_user_holds_an_open_membership_in_root(self):
        self.close_root_memberships()

        membership = ensure_root_membership()

        self.assertEqual(membership.user.username, env.ROOT_USERNAME)
        self.assertEqual(membership.department.code, ROOT_CODE)
        self.assertTrue(membership.is_active)

    def test_closed_root_membership_is_reopened(self):
        self.close_root_memberships()
        membership = ensure_root_membership()
        Membership.objects.filter(pk=membership.pk).update(ended_at=membership.started_at)

        again = ensure_root_membership()

        self.assertNotEqual(again.pk, membership.pk)
        self.assertTrue(again.is_active)

    def test_root_membership_survives_repeated_bootstrap(self):
        user = self.close_root_memberships()
        membership = ensure_root_membership()

        self.assertIsNone(ensure_root_membership())
        self.assertEqual(Membership.objects.filter(user=user, is_active=True).count(), 1)
        self.assertEqual(membership.department.code, ROOT_CODE)

    def test_operator_placement_is_not_overridden(self):
        # Root was moved to another unit by an operator; a deploy must not
        # silently give it a second placement in ROOT.
        self.close_root_memberships()
        membership = ensure_root_membership()
        elsewhere = Department.objects.create(code="ELSE", name="Elsewhere")
        Membership.objects.filter(pk=membership.pk).update(department=elsewhere)

        self.assertIsNone(ensure_root_membership())
        self.assertFalse(
            Membership.objects.filter(user=membership.user, department=ROOT_CODE, is_active=True).exists()
        )

    def test_override_root_forces_root_membership(self):
        self.close_root_memberships()
        membership = ensure_root_membership()
        elsewhere = Department.objects.create(code="ELSE", name="Elsewhere")
        Membership.objects.filter(pk=membership.pk).update(department=elsewhere)

        with mock.patch.object(env, "OVERRIDE_ROOT", True):
            forced = ensure_root_membership()

        self.assertEqual(forced.department.code, ROOT_CODE)
        self.assertTrue(forced.is_active)


class UserAccountMembershipTests(TestCase):
    def test_user_create_opens_no_membership(self):
        # Placement is a membership use case, not an account one: an account
        # created here holds no membership until one is granted.
        serializer = user_serializers.UserCreateSerializer(
            data={"username": "new", "password": "Str0ng-Passw0rd!", "groups": []}
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)

        with bind_actor(_SYS_TEST):
            user = serializer.save()

        self.assertFalse(user.memberships.exists())

    def test_user_update_leaves_membership_alone(self):
        department = Department.objects.create(code="ACTIVE", name="Active")
        with bind_actor(_SYS_TEST):
            user = User.objects.create_user(username="member", password="Str0ng-Passw0rd!")
        open_membership(user, department)

        serializer = user_serializers.UserUpdateSerializer(user, data={"first_name": "Renamed"}, partial=True)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        with bind_actor(_SYS_TEST):
            serializer.save()

        self.assertEqual(user.memberships.get(is_active=True).department, department)


class MembershipAuthenticationRuleTests(TestCase):
    def setUp(self):
        self.department = Department.objects.create(code="ACTIVE", name="Active")
        with bind_actor(_SYS_TEST):
            self.user = User.objects.create_user(username="member", password="Str0ng-Passw0rd!")
        open_membership(self.user, self.department)

    def test_active_user_in_active_department_can_authenticate(self):
        self.assertTrue(user_can_authenticate(self.user))

    def test_user_in_inactive_department_cannot_authenticate(self):
        Department.objects.filter(pk=self.department.pk).update(status=DepartmentStatus.INACTIVE)
        self.user.refresh_from_db()

        self.assertFalse(user_can_authenticate(self.user))

    def test_user_without_open_membership_cannot_authenticate(self):
        membership = Membership.objects.get(user=self.user, is_active=True)
        Membership.objects.filter(pk=membership.pk).update(ended_at=membership.started_at)

        self.assertFalse(user_can_authenticate(self.user))
