from django.urls import path
from apps.companies.api.views import (
    CompanyDashboardView,
    CompanyDetailView,
    CompanyEmployeeListView,
    CompanyListCreateView,
    InviteEmployeeView,
    ReactivateEmployeeView,
    RemoveEmployeeView,
    SuspendEmployeeView,
)

urlpatterns = [
    path("", CompanyListCreateView.as_view(), name="company-list-create"),
    path("<uuid:company_id>/", CompanyDetailView.as_view(), name="company-detail"),
    path("<uuid:company_id>/dashboard/", CompanyDashboardView.as_view(), name="company-dashboard"),
    path("<uuid:company_id>/employees/", CompanyEmployeeListView.as_view(), name="company-employees"),
    path("<uuid:company_id>/employees/invite/", InviteEmployeeView.as_view(), name="company-employee-invite"),
    path("<uuid:company_id>/employees/<int:membership_id>/suspend/", SuspendEmployeeView.as_view(), name="company-employee-suspend"),
    path("<uuid:company_id>/employees/<int:membership_id>/reactivate/", ReactivateEmployeeView.as_view(), name="company-employee-reactivate"),
    path("<uuid:company_id>/employees/<int:membership_id>/", RemoveEmployeeView.as_view(), name="company-employee-remove"),
]
