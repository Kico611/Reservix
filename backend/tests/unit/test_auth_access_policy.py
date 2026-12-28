import unittest
from uuid import uuid4
from datetime import timedelta
from services.auth.access_policy import AccessContext, MembershipScope
from services.auth.session_policy import session_lifetime


class TestAuthAccessPolicy(unittest.TestCase):
    def setUp(self):
        self.user, self.tenant, self.other, self.salon, self.employee = (uuid4() for _ in range(5))

    def context(self, *memberships, superadmin=False):
        return AccessContext(self.user, superadmin, memberships)

    def test_session_lifetime(self):
        self.assertEqual(session_lifetime(False, False), timedelta(hours=12))
        self.assertEqual(session_lifetime(True, False), timedelta(days=30))
        self.assertEqual(session_lifetime(True, True), timedelta(hours=12))
        self.assertEqual(session_lifetime(False, True), timedelta(hours=12))
        for value in (1, 'true', None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                session_lifetime(value, False)

    def test_owner_tenant_scope(self):
        ctx = self.context(MembershipScope('owner', self.tenant))
        self.assertTrue(ctx.can_manage_tenant(self.tenant))
        self.assertFalse(ctx.can_manage_tenant(self.other))
        self.assertTrue(ctx.can_access_employee(self.tenant, uuid4(), uuid4()))
        self.assertFalse(ctx.can_access_employee(self.other, self.salon, self.employee))

    def test_employee_scope(self):
        ctx = self.context(MembershipScope('employee', self.tenant, self.salon, self.employee))
        self.assertFalse(ctx.can_manage_tenant(self.tenant))
        self.assertTrue(ctx.can_access_employee(self.tenant, self.salon, self.employee))
        for scope in ((self.other, self.salon, self.employee), (self.tenant, uuid4(), self.employee),
                      (self.tenant, self.salon, uuid4())):
            self.assertFalse(ctx.can_access_employee(*scope))

    def test_no_privilege_from_missing_or_legacy_memberships(self):
        for ctx in (self.context(), self.context(MembershipScope('admin', self.tenant, self.salon)),
                    self.context(MembershipScope('owner', self.tenant, self.salon))):
            self.assertFalse(ctx.can_manage_tenant(self.tenant))
            self.assertFalse(ctx.can_access_employee(self.tenant, self.salon, self.employee))

    def test_superadmin_global_policy(self):
        ctx = self.context(superadmin=True)
        self.assertTrue(ctx.can_manage_tenant(self.other))
        self.assertTrue(ctx.can_access_employee(self.other, self.salon, self.employee))

    def test_mixed_memberships_do_not_extend_owner_scope(self):
        ctx = self.context(MembershipScope('owner', self.tenant),
                           MembershipScope('employee', self.other, self.salon, self.employee))
        self.assertTrue(ctx.can_manage_tenant(self.tenant))
        self.assertFalse(ctx.can_manage_tenant(self.other))
        self.assertTrue(ctx.can_access_employee(self.other, self.salon, self.employee))
        self.assertFalse(ctx.can_access_employee(self.other, self.salon, uuid4()))
