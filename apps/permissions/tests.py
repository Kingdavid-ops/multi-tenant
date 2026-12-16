from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APITestCase

from apps.branches.models import Branch, Membership as BranchMembership
from apps.companies.models import Company, Membership as CompanyMembership
from apps.permissions.constants import DEFAULT_ROLE_DEFINITIONS
from apps.permissions.models import Permission, Role
from apps.permissions.services import (
    ensure_default_permissions,
    get_branch_and_access,
    has_branch_permission,
    has_company_permission,
    provision_company_roles,
    require_branch_permission,
    require_company_permission,
    require_owner,
)

User = get_user_model()


class RBACUnitTests(TestCase):
    def setUp(self):
        self.perms = ensure_default_permissions()

        self.company_a = Company.objects.create(
            name="Alpha Corp", business_category="Retail", country="Nigeria"
        )
        self.company_b = Company.objects.create(
            name="Beta Corp", business_category="Retail", country="Nigeria"
        )

        self.branch_a1 = Branch.objects.create(
            company=self.company_a, name="Alpha Ikeja", address="Ikeja"
        )
        self.branch_a2 = Branch.objects.create(
            company=self.company_a, name="Alpha Lekki", address="Lekki"
        )
        self.branch_b1 = Branch.objects.create(
            company=self.company_b, name="Beta Abuja", address="Abuja"
        )

        provision_company_roles(self.company_a)
        provision_company_roles(self.company_b)

        self.owner_a = User.objects.create_user(
            username="owner_a", email="owner_a@example.com", password="Password123!"
        )
        self.owner_a_membership = CompanyMembership.objects.create(
            user=self.owner_a,
            company=self.company_a,
            is_owner=True,
            status=CompanyMembership.Status.ACTIVE,
        )

        self.accountant_role_a = Role.objects.get(
            company=self.company_a, name="Accountant", scope=Role.Scope.COMPANY
        )
        self.branch_mgr_role_a = Role.objects.get(
            company=self.company_a, name="Branch Manager", scope=Role.Scope.BRANCH
        )
        self.cashier_role_a = Role.objects.get(
            company=self.company_a, name="Cashier", scope=Role.Scope.BRANCH
        )
        self.cashier_role_b = Role.objects.get(
            company=self.company_b, name="Cashier", scope=Role.Scope.BRANCH
        )
        self.accountant_role_b = Role.objects.get(
            company=self.company_b, name="Accountant", scope=Role.Scope.COMPANY
        )

    def test_company_owner_access(self):
        self.assertTrue(has_company_permission(self.owner_a_membership, "report.view_company"))
        self.assertTrue(has_company_permission(self.owner_a_membership, "role.manage"))
        self.assertTrue(has_branch_permission(self.owner_a_membership, None, "pos.sell"))
        self.assertTrue(has_branch_permission(self.owner_a_membership, None, "branch.manage"))

        company, membership = require_owner(self.owner_a, self.company_a.id)
        self.assertEqual(company.id, self.company_a.id)
        self.assertTrue(membership.is_owner)

        branch, _, branch_membership = require_branch_permission(
            self.owner_a, self.branch_a1.id, "pos.sell"
        )
        self.assertEqual(branch.id, self.branch_a1.id)
        self.assertIsNone(branch_membership)

    def test_company_member_with_and_without_permission(self):
        accountant = User.objects.create_user(
            username="acct_a", email="acct_a@example.com", password="Password123!"
        )
        cm = CompanyMembership.objects.create(
            user=accountant,
            company=self.company_a,
            is_owner=False,
            role=self.accountant_role_a,
            status=CompanyMembership.Status.ACTIVE,
        )

        self.assertTrue(has_company_permission(cm, "report.view_company"))
        self.assertFalse(has_company_permission(cm, "role.manage"))

        require_company_permission(accountant, self.company_a.id, "report.view_company")
        with self.assertRaises(PermissionDenied):
            require_company_permission(accountant, self.company_a.id, "role.manage")
        with self.assertRaises(PermissionDenied):
            require_owner(accountant, self.company_a.id)

    def test_branch_member_with_and_without_permission(self):
        cashier = User.objects.create_user(
            username="cashier_a", email="cashier_a@example.com", password="Password123!"
        )
        cm = CompanyMembership.objects.create(
            user=cashier,
            company=self.company_a,
            is_owner=False,
            status=CompanyMembership.Status.ACTIVE,
        )
        bm = BranchMembership.objects.create(
            membership=cm,
            branch=self.branch_a1,
            role=self.cashier_role_a,
            is_active=True,
        )

        self.assertTrue(has_branch_permission(cm, bm, "pos.sell"))
        self.assertFalse(has_branch_permission(cm, bm, "pos.discount"))

        require_branch_permission(cashier, self.branch_a1.id, "pos.sell")
        with self.assertRaises(PermissionDenied):
            require_branch_permission(cashier, self.branch_a1.id, "pos.discount")
        with self.assertRaises(PermissionDenied):
            get_branch_and_access(cashier, self.branch_a2.id)

    def test_branch_permission_rejected_by_company_level_checks(self):
        manager = User.objects.create_user(
            username="mgr_a", email="mgr_a@example.com", password="Password123!"
        )
        cm = CompanyMembership.objects.create(
            user=manager,
            company=self.company_a,
            is_owner=False,
            status=CompanyMembership.Status.ACTIVE,
        )
        BranchMembership.objects.create(
            membership=cm,
            branch=self.branch_a1,
            role=self.branch_mgr_role_a,
            is_active=True,
        )

        self.assertFalse(has_company_permission(cm, "product.edit_price"))
        self.assertFalse(has_company_permission(cm, "employee.manage"))
        with self.assertRaises(PermissionDenied):
            require_company_permission(manager, self.company_a.id, "employee.manage")

    def test_company_permission_does_not_automatically_grant_branch_access(self):
        accountant = User.objects.create_user(
            username="acct_branch_check", email="acct_bc@example.com", password="Password123!"
        )
        cm = CompanyMembership.objects.create(
            user=accountant,
            company=self.company_a,
            is_owner=False,
            role=self.accountant_role_a,
            status=CompanyMembership.Status.ACTIVE,
        )

        self.assertFalse(has_branch_permission(cm, None, "report.view_branch"))
        with self.assertRaises(PermissionDenied):
            require_branch_permission(accountant, self.branch_a1.id, "report.view_branch")

    def test_suspended_company_membership_cannot_authorize(self):
        accountant = User.objects.create_user(
            username="susp_cm", email="susp_cm@example.com", password="Password123!"
        )
        cm = CompanyMembership.objects.create(
            user=accountant,
            company=self.company_a,
            is_owner=False,
            role=self.accountant_role_a,
            status=CompanyMembership.Status.SUSPENDED,
        )
        bm = BranchMembership.objects.create(
            membership=cm,
            branch=self.branch_a1,
            role=self.cashier_role_a,
            is_active=True,
        )

        self.assertFalse(has_company_permission(cm, "report.view_company"))
        self.assertFalse(has_branch_permission(cm, bm, "pos.sell"))
        with self.assertRaises(PermissionDenied):
            require_company_permission(accountant, self.company_a.id, "report.view_company")
        with self.assertRaises(PermissionDenied):
            require_branch_permission(accountant, self.branch_a1.id, "pos.sell")

    def test_suspended_branch_membership_cannot_authorize(self):
        cashier = User.objects.create_user(
            username="susp_bm", email="susp_bm@example.com", password="Password123!"
        )
        cm = CompanyMembership.objects.create(
            user=cashier,
            company=self.company_a,
            is_owner=False,
            status=CompanyMembership.Status.ACTIVE,
        )
        bm = BranchMembership.objects.create(
            membership=cm,
            branch=self.branch_a1,
            role=self.cashier_role_a,
            is_active=False,
        )

        self.assertFalse(has_branch_permission(cm, bm, "pos.sell"))
        with self.assertRaises(PermissionDenied):
            require_branch_permission(cashier, self.branch_a1.id, "pos.sell")

    def test_cross_company_branch_assignment_prevented(self):
        user = User.objects.create_user(
            username="cross_branch", email="cross_branch@example.com", password="Password123!"
        )
        cm_a = CompanyMembership.objects.create(
            user=user,
            company=self.company_a,
            is_owner=False,
            status=CompanyMembership.Status.ACTIVE,
        )

        with self.assertRaises(ValidationError):
            BranchMembership.objects.create(
                membership=cm_a,
                branch=self.branch_b1,
                role=self.cashier_role_a,
            )

    def test_cross_company_role_assignment_prevented(self):
        user = User.objects.create_user(
            username="cross_role", email="cross_role@example.com", password="Password123!"
        )

        with self.assertRaises(ValidationError):
            CompanyMembership.objects.create(
                user=user,
                company=self.company_a,
                is_owner=False,
                role=self.accountant_role_b,
            )

        cm_a = CompanyMembership.objects.create(
            user=user,
            company=self.company_a,
            is_owner=False,
            status=CompanyMembership.Status.ACTIVE,
        )
        with self.assertRaises(ValidationError):
            BranchMembership.objects.create(
                membership=cm_a,
                branch=self.branch_a1,
                role=self.cashier_role_b,
            )

    def test_invalid_role_scope_assignments_prevented(self):
        user = User.objects.create_user(
            username="bad_scope", email="bad_scope@example.com", password="Password123!"
        )

        with self.assertRaises(ValidationError):
            CompanyMembership.objects.create(
                user=user,
                company=self.company_a,
                is_owner=False,
                role=self.cashier_role_a,
            )

        cm_a = CompanyMembership.objects.create(
            user=user,
            company=self.company_a,
            is_owner=False,
            status=CompanyMembership.Status.ACTIVE,
        )
        with self.assertRaises(ValidationError):
            BranchMembership.objects.create(
                membership=cm_a,
                branch=self.branch_a1,
                role=self.accountant_role_a,
            )

    def test_duplicate_role_prevention_and_scope_uniqueness(self):
        with transaction.atomic():
            with self.assertRaises(IntegrityError):
                Role.objects.create(
                    company=self.company_a,
                    name="Cashier",
                    scope=Role.Scope.BRANCH,
                )

        company_cashier = Role.objects.create(
            company=self.company_a,
            name="Cashier",
            scope=Role.Scope.COMPANY,
        )
        self.assertEqual(company_cashier.scope, Role.Scope.COMPANY)

    def test_default_role_provisioning_and_repeated_provisioning_preserves_custom_edits(self):
        company_c = Company.objects.create(
            name="Gamma Corp", business_category="Retail", country="Nigeria"
        )
        roles = provision_company_roles(company_c)
        self.assertEqual(len(roles), len(DEFAULT_ROLE_DEFINITIONS))

        accountant = Role.objects.get(
            company=company_c, name="Accountant", scope=Role.Scope.COMPANY
        )
        self.assertTrue(accountant.is_system_role)
        expected_codenames = set(DEFAULT_ROLE_DEFINITIONS["Accountant"]["permissions"])
        self.assertEqual(
            set(accountant.permissions.values_list("codename", flat=True)),
            expected_codenames,
        )

        custom_perm = Permission.objects.get(codename="audit.view")
        accountant.permissions.add(custom_perm)
        provision_company_roles(company_c)

        self.assertEqual(
            Role.objects.filter(company=company_c).count(),
            len(DEFAULT_ROLE_DEFINITIONS),
        )
        accountant.refresh_from_db()
        self.assertIn(
            "audit.view",
            set(accountant.permissions.values_list("codename", flat=True)),
        )


class RBACAPITests(APITestCase):
    def _register(self, email, company_name, branch_name):
        resp = self.client.post(
            "/api/v1/auth/register/",
            {
                "owner_name": "Ada Owner",
                "email": email,
                "password": "StrongPassword123!",
                "company_name": company_name,
                "business_category": "Retail",
                "country": "Nigeria",
                "branch_name": branch_name,
                "branch_address": "1 Main St",
            },
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        return resp.data

    def _auth(self, token):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def test_api_scope_enforcement_and_cross_tenant_validation(self):
        comp_a = self._register("ceo1@example.com", "Tenant A", "Branch A1")
        comp_b = self._register("ceo2@example.com", "Tenant B", "Branch B1")
        company_a_id = comp_a["company"]["id"]
        branch_a1_id = comp_a["initial_branch"]["id"]
        company_b_id = comp_b["company"]["id"]
        branch_b1_id = comp_b["initial_branch"]["id"]

        self._auth(comp_a["access"])

        acct_role_a = Role.objects.get(
            company_id=company_a_id, name="Accountant", scope=Role.Scope.COMPANY
        )
        mgr_role_a = Role.objects.get(
            company_id=company_a_id, name="Branch Manager", scope=Role.Scope.BRANCH
        )
        cashier_role_b = Role.objects.get(
            company_id=company_b_id, name="Cashier", scope=Role.Scope.BRANCH
        )

        invite_acct = self.client.post(
            f"/api/v1/companies/{company_a_id}/employees/invite/",
            {
                "email": "acct_api@example.com",
                "full_name": "Api Accountant",
                "password": "AcctPassword123!",
                "company_role_id": acct_role_a.id,
            },
            format="json",
        )
        self.assertEqual(invite_acct.status_code, status.HTTP_201_CREATED, invite_acct.data)
        acct_membership_id = invite_acct.data["id"]

        bad_scope_invite = self.client.post(
            f"/api/v1/companies/{company_a_id}/employees/invite/",
            {
                "email": "bad_scope@example.com",
                "full_name": "Bad Scope",
                "password": "BadPassword123!",
                "role_id": acct_role_a.id,
                "branch_ids": [branch_a1_id],
            },
            format="json",
        )
        self.assertEqual(bad_scope_invite.status_code, status.HTTP_400_BAD_REQUEST)

        cross_role_assign = self.client.post(
            f"/api/v1/branches/{branch_a1_id}/assign-employee/",
            {"membership_id": acct_membership_id, "role_id": cashier_role_b.id},
            format="json",
        )
        self.assertEqual(cross_role_assign.status_code, status.HTTP_400_BAD_REQUEST)

        dup_role = self.client.post(
            f"/api/v1/permissions/companies/{company_a_id}/roles/",
            {"name": "Accountant", "scope": "company", "permissions": ["sale.view"]},
            format="json",
        )
        self.assertEqual(dup_role.status_code, status.HTTP_400_BAD_REQUEST)

        invite_mgr = self.client.post(
            f"/api/v1/companies/{company_a_id}/employees/invite/",
            {
                "email": "mgr_api@example.com",
                "full_name": "Api Manager",
                "password": "MgrPassword123!",
                "role_id": mgr_role_a.id,
                "branch_ids": [branch_a1_id],
            },
            format="json",
        )
        self.assertEqual(invite_mgr.status_code, status.HTTP_201_CREATED, invite_mgr.data)

        self.client.credentials()
        acct_login = self.client.post(
            "/api/v1/auth/login/",
            {"email": "acct_api@example.com", "password": "AcctPassword123!"},
            format="json",
        )
        self.assertEqual(acct_login.status_code, status.HTTP_200_OK)
        self._auth(acct_login.data["access"])
        self.assertEqual(
            self.client.get(f"/api/v1/companies/{company_a_id}/dashboard/").status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            self.client.get(f"/api/v1/branches/{branch_a1_id}/reports/summary/").status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.client.credentials()
        mgr_login = self.client.post(
            "/api/v1/auth/login/",
            {"email": "mgr_api@example.com", "password": "MgrPassword123!"},
            format="json",
        )
        self.assertEqual(mgr_login.status_code, status.HTTP_200_OK)
        self._auth(mgr_login.data["access"])
        self.assertEqual(
            self.client.get(f"/api/v1/branches/{branch_a1_id}/reports/summary/").status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            self.client.get(f"/api/v1/companies/{company_a_id}/employees/").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.get(f"/api/v1/branches/{branch_b1_id}/").status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_delegation_boundary_removal_cleanup_and_inactive_visibility(self):
        comp = self._register("owner_rev@example.com", "Review Corp", "Main Branch")
        company_id = comp["company"]["id"]
        branch_id = comp["initial_branch"]["id"]
        self._auth(comp["access"])

        acct_role = Role.objects.get(
            company_id=company_id, name="Accountant", scope=Role.Scope.COMPANY
        )
        cashier_role = Role.objects.get(
            company_id=company_id, name="Cashier", scope=Role.Scope.BRANCH
        )
        mgr_role = Role.objects.get(
            company_id=company_id, name="Branch Manager", scope=Role.Scope.BRANCH
        )
        delegated_company_role = Role.objects.create(
            company_id=company_id,
            name="People Ops",
            scope=Role.Scope.COMPANY,
        )
        delegated_company_role.permissions.add(
            Permission.objects.get(codename="employee.manage"),
            Permission.objects.get(codename="employee.view"),
        )

        # Invite an employee with a company-scoped role (People Ops) + branch assignment
        inv_resp = self.client.post(
            f"/api/v1/companies/{company_id}/employees/invite/",
            {
                "email": "people_ops@example.com",
                "full_name": "People Ops",
                "password": "PeoplePassword123!",
                "company_role_id": delegated_company_role.id,
                "role_id": mgr_role.id,
                "branch_ids": [branch_id],
            },
            format="json",
        )
        self.assertEqual(inv_resp.status_code, status.HTTP_201_CREATED, inv_resp.data)
        ops_membership_id = inv_resp.data["id"]

        # Re-inviting active employee without company_role_id preserves existing company role
        reinv_active = self.client.post(
            f"/api/v1/companies/{company_id}/employees/invite/",
            {
                "email": "people_ops@example.com",
                "full_name": "People Ops",
                "role_id": mgr_role.id,
                "branch_ids": [branch_id],
            },
            format="json",
        )
        self.assertEqual(reinv_active.status_code, status.HTTP_201_CREATED)
        self.assertEqual(reinv_active.data["company_role_id"], delegated_company_role.id)

        # Non-owner with employee.manage CANNOT assign a company_role_id
        self.client.credentials()
        ops_login = self.client.post(
            "/api/v1/auth/login/",
            {"email": "people_ops@example.com", "password": "PeoplePassword123!"},
            format="json",
        )
        self.assertEqual(ops_login.status_code, status.HTTP_200_OK)
        self._auth(ops_login.data["access"])
        escalate_resp = self.client.post(
            f"/api/v1/companies/{company_id}/employees/invite/",
            {
                "email": "escalate@example.com",
                "full_name": "Escalate User",
                "password": "EscalatePassword123!",
                "company_role_id": acct_role.id,
            },
            format="json",
        )
        self.assertEqual(escalate_resp.status_code, status.HTTP_403_FORBIDDEN)

        # Deactivating branch assignment hides branch from list endpoints and employee roster
        self._auth(comp["access"])
        deact_resp = self.client.post(
            f"/api/v1/branches/{branch_id}/assign-employee/",
            {"membership_id": ops_membership_id, "role_id": mgr_role.id, "is_active": False},
            format="json",
        )
        self.assertEqual(deact_resp.status_code, status.HTTP_200_OK)
        self.assertFalse(deact_resp.data["is_active"])

        # Updating role on deactivated assignment without is_active preserves is_active=False
        upd_deact = self.client.post(
            f"/api/v1/branches/{branch_id}/assign-employee/",
            {"membership_id": ops_membership_id, "role_id": cashier_role.id},
            format="json",
        )
        self.assertEqual(upd_deact.status_code, status.HTTP_200_OK)
        self.assertFalse(upd_deact.data["is_active"])

        # Re-inviting active employee to branch preserves is_active=False
        reinv_branch = self.client.post(
            f"/api/v1/companies/{company_id}/employees/invite/",
            {
                "email": "people_ops@example.com",
                "full_name": "People Ops",
                "role_id": mgr_role.id,
                "branch_ids": [branch_id],
            },
            format="json",
        )
        self.assertEqual(reinv_branch.status_code, status.HTTP_201_CREATED)
        self.assertFalse(
            BranchMembership.objects.get(
                membership_id=ops_membership_id, branch_id=branch_id
            ).is_active
        )

        # Inactive branch assignment must grant no branch list or roster visibility
        self._auth(ops_login.data["access"])
        self.assertEqual(self.client.get("/api/v1/branches/").data, [])
        self.assertEqual(
            self.client.get(f"/api/v1/branches/?company={company_id}").data,
            [],
        )
        self.assertEqual(
            self.client.get(f"/api/v1/companies/{company_id}/employees/").data,
            [],
        )

        # Owner removes employee -> clears company role; branch-only reinvite does NOT restore it
        self._auth(comp["access"])
        del_resp = self.client.delete(
            f"/api/v1/companies/{company_id}/employees/{ops_membership_id}/"
        )
        self.assertEqual(del_resp.status_code, status.HTTP_204_NO_CONTENT)
        removed_cm = CompanyMembership.objects.get(id=ops_membership_id)
        self.assertIsNone(removed_cm.role_id)

        reinv_removed = self.client.post(
            f"/api/v1/companies/{company_id}/employees/invite/",
            {
                "email": "people_ops@example.com",
                "full_name": "People Ops",
                "role_id": cashier_role.id,
                "branch_ids": [branch_id],
            },
            format="json",
        )
        self.assertEqual(reinv_removed.status_code, status.HTTP_201_CREATED)
        self.assertIsNone(reinv_removed.data["company_role_id"])
