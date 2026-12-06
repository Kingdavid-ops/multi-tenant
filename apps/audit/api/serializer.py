from rest_framework import serializers
from apps.audit.models import AuditLog


class AuditLogSerializer(serializers.ModelSerializer):
    user_email = serializers.EmailField(source="user.email", read_only=True, default=None)
    branch_name = serializers.CharField(source="branch.name", read_only=True, default=None)

    class Meta:
        model = AuditLog
        fields = [
            "id",
            "company",
            "branch",
            "branch_name",
            "user",
            "user_email",
            "action",
            "target_model",
            "target_id",
            "device_info",
            "metadata",
            "created_at",
        ]
