from django.db import models

# Create your models here.



# permissions/models.py

from django.db import models


class Permission(models.Model):
    name = models.CharField(max_length=100)
    codename = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)

    def __str__(self):
        return self.codename


class Role(models.Model):
    class Scope(models.TextChoices):
        COMPANY = "company", "Company"
        BRANCH = "branch", "Branch"

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="roles"
    )

    name = models.CharField(max_length=100)

    scope = models.CharField(
        max_length=20,
        choices=Scope.choices
    )

    permissions = models.ManyToManyField(
        Permission,
        blank=True,
        related_name="roles"
    )

    is_system_role = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["company", "name", "scope"],
                name="unique_company_role_name_scope",
            )
        ]

    def __str__(self):
        return f"{self.company.name} - {self.name} ({self.scope})"
