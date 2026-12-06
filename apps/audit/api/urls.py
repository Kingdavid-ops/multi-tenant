from django.urls import path
from apps.audit.api.views import company_audit_logs

urlpatterns = [
    path("companies/<uuid:company_id>/logs/", company_audit_logs, name="company-audit-logs"),
]
