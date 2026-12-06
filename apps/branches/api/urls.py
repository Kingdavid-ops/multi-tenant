from django.urls import path
from apps.branches.api.views import (
    assign_branch_employee,
    branch,
    branch_detail,
    branch_report_summary,
)

urlpatterns = [
    path("branches/", branch, name="branches"),
    path("", branch, name="branch-list-create"),
    path("<uuid:branch_id>/", branch_detail, name="branch-detail"),
    path("<uuid:branch_id>/assign-employee/", assign_branch_employee, name="branch-assign-employee"),
    path("<uuid:branch_id>/reports/summary/", branch_report_summary, name="branch-report-summary"),
]
