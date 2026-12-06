import uuid

from django.db import models
from apps.companies.models import Company


class Branch(models.Model):

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False
    )

    company = models.ForeignKey(
        Company,
        on_delete=models.PROTECT,
        related_name="branches"
    )

    name = models.CharField(max_length=255)

    address = models.TextField()

    phone_number = models.CharField(max_length=20, blank=True, default="")

    operating_hours = models.JSONField(default=dict, blank=True)

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(
        auto_now_add=True
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.company.name} - {self.name}"


class Membership(models.Model):
    membership = models.ForeignKey(
        "companies.Membership",
        on_delete=models.CASCADE,
        # related_name="branch_assignments"
    )

    branch = models.ForeignKey(
        Branch,
        on_delete=models.PROTECT,
        # related_name="employee_assignments"
    )

    role = models.ForeignKey(
        "permissions.Role",
        on_delete=models.PROTECT,
        # related_name="branch_assignments"
    )


    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["membership", "branch"],
                name="unique_membership_branch"
            )
        ]

    def __str__(self):
        return f"{self.membership.user} - {self.branch.name}"