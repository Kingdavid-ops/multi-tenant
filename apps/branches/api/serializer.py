from rest_framework import serializers
from apps.branches.models import Branch, Membership as BranchMembership


class BranchSerializer(serializers.ModelSerializer):
    class Meta:
        model = Branch
        fields = "__all__"
        read_only_fields = ["id", "created_at", "updated_at"]


class BranchUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Branch
        fields = ["name", "address", "phone_number", "operating_hours", "is_active"]


class AssignBranchEmployeeSerializer(serializers.Serializer):
    membership_id = serializers.IntegerField()
    role_id = serializers.IntegerField()
    is_active = serializers.BooleanField(required=False, default=True)


class BranchAssignmentResponseSerializer(serializers.ModelSerializer):
    class Meta:
        model = BranchMembership
        fields = ["id", "membership", "branch", "role", "is_active"]
