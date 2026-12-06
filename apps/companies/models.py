import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class Company(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False
    )

    name = models.CharField(max_length=255)

    business_category = models.CharField(
        max_length=100
    )

    country = models.CharField(max_length=100,blank=True, default=" ")

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    def __str__(self):
        return self.name


class Membership(models.Model):

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        SUSPENDED = "suspended", "Suspended"
        REMOVED = "removed", "Removed"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="company_memberships"
    )

    company = models.ForeignKey(
        Company,
        on_delete=models.PROTECT,
        related_name="memberships"
    )

    is_owner = models.BooleanField(default=False)

    role = models.ForeignKey(
        "permissions.Role",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="company_memberships",
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "company"],
                name="unique_company_membership"
            )
        ]

    def clean(self):
        super().clean()
        if self.role_id is not None:
            if self.role.company_id != self.company_id:
                raise ValidationError(
                    {"role": "Assigned role must belong to the same company as the membership."}
                )
            if self.role.scope != self.role.Scope.COMPANY:
                raise ValidationError(
                    {"role": "Company membership can only be assigned a company-scoped role."}
                )

    def save(self, *args, **kwargs):
        self.clean()
        return super().save(*args, **kwargs)
