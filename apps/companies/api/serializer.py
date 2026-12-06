from django.contrib.auth import get_user_model
from rest_framework import serializers

from apps.branches.models import Membership as BranchMembership
from apps.companies.models import Company, Membership

User = get_user_model()


class CompanySerializer(serializers.ModelSerializer):
    class Meta:
        model = Company
        fields = "__all__"


class MembershipSerializer(serializers.ModelSerializer):
    company = CompanySerializer(read_only=True)

    class Meta:
        model = Membership
        fields = "__all__"


class EmployeeBranchAssignmentSerializer(serializers.ModelSerializer):
    branch_id = serializers.UUIDField(source="branch.id", read_only=True)
    branch_name = serializers.CharField(source="branch.name", read_only=True)
    role_id = serializers.IntegerField(source="role.id", read_only=True)
    role_name = serializers.CharField(source="role.name", read_only=True)

    class Meta:
        model = BranchMembership
        fields = ["id", "branch_id", "branch_name", "role_id", "role_name", "is_active"]


class EmployeeMembershipSerializer(serializers.ModelSerializer):
    user_id = serializers.IntegerField(source="user.id", read_only=True)
    email = serializers.EmailField(source="user.email", read_only=True)
    first_name = serializers.CharField(source="user.first_name", read_only=True)
    last_name = serializers.CharField(source="user.last_name", read_only=True)
    phone_number = serializers.CharField(source="user.phone_number", read_only=True)
    company_role_id = serializers.IntegerField(source="role.id", read_only=True, allow_null=True)
    company_role_name = serializers.CharField(source="role.name", read_only=True, allow_null=True)
    branch_assignments = EmployeeBranchAssignmentSerializer(
        source="membership_set", many=True, read_only=True
    )

    class Meta:
        model = Membership
        fields = [
            "id",
            "user_id",
            "email",
            "first_name",
            "last_name",
            "phone_number",
            "is_owner",
            "company_role_id",
            "company_role_name",
            "status",
            "created_at",
            "branch_assignments",
        ]


class InviteEmployeeSerializer(serializers.Serializer):
    email = serializers.EmailField()
    full_name = serializers.CharField(max_length=150)
    phone_number = serializers.CharField(max_length=20, required=False, allow_blank=True, default="")
    password = serializers.CharField(write_only=True, min_length=8, required=False)
    company_role_id = serializers.IntegerField(required=False, allow_null=True)
    role_id = serializers.IntegerField(required=False, allow_null=True)
    branch_ids = serializers.ListField(
        child=serializers.UUIDField(),
        required=False,
        default=list,
    )

    def validate(self, attrs):
        company_role_id = attrs.get("company_role_id")
        role_id = attrs.get("role_id")
        branch_ids = attrs.get("branch_ids") or []

        if not company_role_id and not branch_ids:
            raise serializers.ValidationError(
                "Provide either company_role_id or branch_ids with role_id."
            )
        if branch_ids and not role_id:
            raise serializers.ValidationError(
                {"role_id": "role_id is required when assigning branches."}
            )
        if role_id and not branch_ids:
            raise serializers.ValidationError(
                {"branch_ids": "branch_ids is required when assigning a branch role."}
            )
        return attrs
