from django.urls import path
from apps.branches.api.views import (
    AssignBranchEmployeeView,
    BranchDetailView,
    BranchListCreateView,
    BranchReportSummaryView,
)

urlpatterns = [
    path("", BranchListCreateView.as_view(), name="branch-list-create"),
    path("<uuid:branch_id>/", BranchDetailView.as_view(), name="branch-detail"),
    path("<uuid:branch_id>/assign-employee/", AssignBranchEmployeeView.as_view(), name="branch-assign-employee"),
    path("<uuid:branch_id>/reports/summary/", BranchReportSummaryView.as_view(), name="branch-report-summary"),
]
