import logging

from django.db import migrations

logger = logging.getLogger(__name__)


def reconcile_legacy_company_roles(apps, schema_editor):
    """
    Transfer unambiguous same-company, company-scoped legacy role assignments from
    branches.Membership to companies.Membership.role.
    Conflicting legacy company-scoped roles are left unset for explicit owner review,
    and branch-scoped roles are never promoted.
    """
    CompanyMembership = apps.get_model("companies", "Membership")
    BranchMembership = apps.get_model("branches", "Membership")

    for cm in CompanyMembership.objects.filter(is_owner=False, role__isnull=True).iterator():
        company_role_ids = list(
            BranchMembership.objects.filter(
                membership_id=cm.id,
                role__company_id=cm.company_id,
                role__scope="company",
            )
            .values_list("role_id", flat=True)
            .distinct()
        )
        if len(company_role_ids) == 1:
            CompanyMembership.objects.filter(id=cm.id, role__isnull=True).update(
                role_id=company_role_ids[0]
            )
        elif len(company_role_ids) > 1:
            logger.warning(
                "Skipping automatic company role migration for membership %s in company %s: "
                "multiple conflicting company-scoped legacy roles (%s) require explicit owner selection.",
                cm.id,
                cm.company_id,
                company_role_ids,
            )


class Migration(migrations.Migration):

    dependencies = [
        ("branches", "0004_membership_is_active"),
        ("companies", "0004_membership_role"),
        ("permissions", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(reconcile_legacy_company_roles, migrations.RunPython.noop),
    ]
