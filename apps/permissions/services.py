from django.db import transaction
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from apps.branches.models import Branch, Membership as BranchMembership
from apps.companies.models import Company, Membership as CompanyMembership
from apps.permissions.constants import DEFAULT_ROLE_DEFINITIONS, SYSTEM_PERMISSIONS
from apps.permissions.models import Permission, Role


def ensure_default_permissions() -> dict[str, Permission]:
    """Ensure all canonical system permissions exist in the database."""
    existing = {p.codename: p for p in Permission.objects.all()}
    to_create = []
    for codename, name, description in SYSTEM_PERMISSIONS:
        if codename not in existing:
            to_create.append(
                Permission(codename=codename, name=name, description=description)
            )
    if to_create:
        Permission.objects.bulk_create(to_create, ignore_conflicts=True)
        existing = {p.codename: p for p in Permission.objects.all()}
    return existing


@transaction.atomic
def provision_company_roles(company: Company) -> list[Role]:
    """Seed default system roles for a newly created company."""
    perm_map = ensure_default_permissions()
    created_roles = []
    for role_name, cfg in DEFAULT_ROLE_DEFINITIONS.items():
        role, _ = Role.objects.get_or_create(
            company=company,
            name=role_name,
            defaults={
                "scope": cfg["scope"],
                "is_system_role": True,
            },
        )
        role_perms = [perm_map[c] for c in cfg["permissions"] if c in perm_map]
        role.permissions.set(role_perms)
        created_roles.append(role)
    return created_roles


def get_company_and_membership(user, company_id) -> tuple[Company, CompanyMembership]:
    """Verify user is an active member of the requested company."""
    try:
        company = Company.objects.get(id=company_id)
    except (Company.DoesNotExist, ValueError):
        raise NotFound("Company not found.")

    membership = (
        CompanyMembership.objects.select_related("company")
        .filter(
            user=user,
            company=company,
            status=CompanyMembership.Status.ACTIVE,
        )
        .first()
    )
    if not membership:
        raise PermissionDenied("You do not have active access to this company.")
    return company, membership


def get_branch_and_access(
    user, branch_id
) -> tuple[Branch, CompanyMembership, BranchMembership | None]:
    """
    Verify user belongs to the branch's company (active) and either owns the company
    or holds a branch assignment for that branch.
    """
    try:
        branch = Branch.objects.select_related("company").get(id=branch_id)
    except (Branch.DoesNotExist, ValueError):
        raise NotFound("Branch not found.")

    company_membership = (
        CompanyMembership.objects.select_related("company")
        .filter(
            user=user,
            company=branch.company,
            status=CompanyMembership.Status.ACTIVE,
        )
        .first()
    )
    if not company_membership:
        raise PermissionDenied("You do not have active access to this company.")

    if company_membership.is_owner:
        return branch, company_membership, None

    branch_membership = (
        BranchMembership.objects.select_related("role")
        .prefetch_related("role__permissions")
        .filter(membership=company_membership, branch=branch)
        .first()
    )
    if not branch_membership:
        raise PermissionDenied("You are not assigned to this branch.")
    return branch, company_membership, branch_membership


def has_company_permission(
    company_membership: CompanyMembership,
    codename: str,
) -> bool:
    """Check whether a user has a permission at the company level."""
    if company_membership.is_owner:
        return True
    return BranchMembership.objects.filter(
        membership=company_membership,
        role__permissions__codename=codename,
    ).exists()


def has_branch_permission(
    company_membership: CompanyMembership,
    branch_membership: BranchMembership | None,
    codename: str,
) -> bool:
    """Check whether a user has a permission on a specific branch."""
    if company_membership.is_owner:
        return True
    if not branch_membership:
        return False
    return branch_membership.role.permissions.filter(codename=codename).exists()


def require_company_permission(user, company_id, codename: str) -> tuple[Company, CompanyMembership]:
    """Enforce active company membership and permission codename."""
    company, membership = get_company_and_membership(user, company_id)
    if not has_company_permission(membership, codename):
        raise PermissionDenied(f"Missing required permission: {codename}")
    return company, membership


def require_owner(user, company_id) -> tuple[Company, CompanyMembership]:
    """Enforce that the authenticated user is an active owner (CEO) of the company."""
    company, membership = get_company_and_membership(user, company_id)
    if not membership.is_owner:
        raise PermissionDenied("Only the company owner (CEO) can perform this action.")
    return company, membership


def require_branch_permission(
    user, branch_id, codename: str
) -> tuple[Branch, CompanyMembership, BranchMembership | None]:
    """Enforce active branch membership and permission codename."""
    branch, company_membership, branch_membership = get_branch_and_access(user, branch_id)
    if not has_branch_permission(company_membership, branch_membership, codename):
        raise PermissionDenied(f"Missing required branch permission: {codename}")
    return branch, company_membership, branch_membership


def revoke_user_tokens(user) -> None:
    """Blacklist all outstanding JWT refresh tokens for a suspended/removed user."""
    tokens = OutstandingToken.objects.filter(user=user)
    for token in tokens:
        BlacklistedToken.objects.get_or_create(token=token)
