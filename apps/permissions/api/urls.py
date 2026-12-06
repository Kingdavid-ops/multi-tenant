from django.urls import path
from apps.permissions.api.views import (
    company_role_detail,
    company_roles,
    permission_list,
)

urlpatterns = [
    path("", permission_list, name="permission-list"),
    path("companies/<uuid:company_id>/roles/", company_roles, name="company-roles"),
    path("companies/<uuid:company_id>/roles/<int:role_id>/", company_role_detail, name="company-role-detail"),
]
