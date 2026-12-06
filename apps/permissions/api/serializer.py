from rest_framework import serializers
from apps.permissions.models import Permission, Role


class PermissionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Permission
        fields = ["id", "name", "codename", "description"]


class RoleSerializer(serializers.ModelSerializer):
    permissions = serializers.SlugRelatedField(
        many=True,
        slug_field="codename",
        queryset=Permission.objects.all(),
        required=False,
    )

    class Meta:
        model = Role
        fields = ["id", "company", "name", "scope", "permissions", "is_system_role"]
        read_only_fields = ["id", "company", "is_system_role"]

    def validate(self, attrs):
        company = self.context.get("company") or (self.instance.company if self.instance else None)
        name = attrs.get("name", self.instance.name if self.instance else None)
        scope = attrs.get("scope", self.instance.scope if self.instance else None)

        if self.instance and "scope" in attrs and attrs["scope"] != self.instance.scope:
            if self.instance.membership_set.exists() or self.instance.company_memberships.exists():
                raise serializers.ValidationError(
                    {"scope": "Cannot change the scope of a role that is currently assigned."}
                )

        if company and name and scope:
            qs = Role.objects.filter(company=company, name__iexact=name, scope=scope)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(
                    {"name": "A role with this name and scope already exists in this company."}
                )
        return attrs
