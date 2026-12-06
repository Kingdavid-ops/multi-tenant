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

    def validate_name(self, value):
        company = self.context.get("company")
        if company:
            qs = Role.objects.filter(company=company, name__iexact=value)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError("A role with this name already exists in this company.")
        return value
