from django.urls import path
from apps.companies.api.views import (
    company,
    company_dashboard,
    company_detail,
    company_employees,
    invite_employee,
    reactivate_employee,
    remove_employee,
    suspend_employee,
)

urlpatterns = [
    path("company/", company, name="company"),
    path("", company, name="company-list-create"),
    path("<uuid:company_id>/", company_detail, name="company-detail"),
    path("<uuid:company_id>/dashboard/", company_dashboard, name="company-dashboard"),
    path("<uuid:company_id>/employees/", company_employees, name="company-employees"),
    path("<uuid:company_id>/employees/invite/", invite_employee, name="company-employee-invite"),
    path("<uuid:company_id>/employees/<int:membership_id>/suspend/", suspend_employee, name="company-employee-suspend"),
    path("<uuid:company_id>/employees/<int:membership_id>/reactivate/", reactivate_employee, name="company-employee-reactivate"),
    path("<uuid:company_id>/employees/<int:membership_id>/", remove_employee, name="company-employee-remove"),
]
