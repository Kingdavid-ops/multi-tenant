from django.urls import path
from apps.audit.api.views import CompanyAuditLogsView

urlpatterns = [
    path("companies/<uuid:company_id>/logs/", CompanyAuditLogsView.as_view(), name="company-audit-logs"),
]
