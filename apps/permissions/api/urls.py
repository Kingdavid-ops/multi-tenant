from django.urls import path
from apps.permissions.api.views import (
    CompanyRoleDetailView,
    CompanyRolesView,
    PermissionListView,
)

urlpatterns = [
    path("", PermissionListView.as_view(), name="permission-list"),
    path("companies/<uuid:company_id>/roles/", CompanyRolesView.as_view(), name="company-roles"),
    path("companies/<uuid:company_id>/roles/<int:role_id>/", CompanyRoleDetailView.as_view(), name="company-role-detail"),
]
