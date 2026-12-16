from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.api.serializer import AuditLogSerializer
from apps.audit.models import AuditLog
from apps.permissions.services import require_company_permission


class CompanyAuditLogsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=AuditLogSerializer(many=True), tags=["Audit"])
    def get(self, request, company_id):
        company, _ = require_company_permission(request.user, company_id, "audit.view")
        qs = AuditLog.objects.filter(company=company).select_related("user", "branch")

        action = request.query_params.get("action")
        if action:
            qs = qs.filter(action=action)
        branch_id = request.query_params.get("branch")
        if branch_id:
            qs = qs.filter(branch_id=branch_id)

        return Response(AuditLogSerializer(qs[:200], many=True).data)
