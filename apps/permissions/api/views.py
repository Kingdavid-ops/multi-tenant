from django.db import transaction
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import log_audit
from apps.permissions.api.serializer import PermissionSerializer, RoleSerializer
from apps.permissions.models import Permission, Role
from apps.permissions.services import (
    ensure_default_permissions,
    get_company_and_membership,
    require_company_permission,
)


class PermissionListView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=PermissionSerializer(many=True), tags=["Permissions"])
    def get(self, request):
        ensure_default_permissions()
        permissions = Permission.objects.all().order_by("codename")
        return Response(PermissionSerializer(permissions, many=True).data)


class CompanyRolesView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=RoleSerializer(many=True), tags=["Permissions"])
    def get(self, request, company_id):
        company, _ = get_company_and_membership(request.user, company_id)
        roles = Role.objects.filter(company=company).prefetch_related("permissions").order_by("name")
        return Response(RoleSerializer(roles, many=True).data)

    @extend_schema(request=RoleSerializer, responses=RoleSerializer, tags=["Permissions"])
    def post(self, request, company_id):
        company, _ = require_company_permission(request.user, company_id, "role.manage")
        serializer = RoleSerializer(data=request.data, context={"company": company})
        serializer.is_valid(raise_exception=True)
        role = serializer.save(company=company, is_system_role=False)
        log_audit(
            company=company,
            user=request.user,
            action="role.created",
            target_model="Role",
            target_id=role.id,
            metadata={"name": role.name, "scope": role.scope},
        )
        return Response(RoleSerializer(role).data, status=status.HTTP_201_CREATED)


class CompanyRoleDetailView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=RoleSerializer, tags=["Permissions"])
    def get(self, request, company_id, role_id):
        company, _ = get_company_and_membership(request.user, company_id)
        role = Role.objects.prefetch_related("permissions").filter(id=role_id, company=company).first()
        if not role:
            return Response({"detail": "Role not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(RoleSerializer(role).data)

    @extend_schema(request=RoleSerializer, responses=RoleSerializer, tags=["Permissions"])
    def patch(self, request, company_id, role_id):
        company, _ = require_company_permission(request.user, company_id, "role.manage")
        with transaction.atomic():
            role = (
                Role.objects.select_for_update()
                .prefetch_related("permissions")
                .filter(id=role_id, company=company)
                .first()
            )
            if not role:
                return Response({"detail": "Role not found."}, status=status.HTTP_404_NOT_FOUND)

            serializer = RoleSerializer(
                role,
                data=request.data,
                partial=True,
                context={"company": company},
            )
            serializer.is_valid(raise_exception=True)
            role = serializer.save()
            log_audit(
                company=company,
                user=request.user,
                action="role.updated",
                target_model="Role",
                target_id=role.id,
                metadata={"name": role.name},
            )
            return Response(RoleSerializer(role).data)

    @extend_schema(tags=["Permissions"])
    def delete(self, request, company_id, role_id):
        company, _ = require_company_permission(request.user, company_id, "role.manage")
        with transaction.atomic():
            role = (
                Role.objects.select_for_update()
                .prefetch_related("permissions")
                .filter(id=role_id, company=company)
                .first()
            )
            if not role:
                return Response({"detail": "Role not found."}, status=status.HTTP_404_NOT_FOUND)

            if role.is_system_role:
                return Response(
                    {"detail": "System roles cannot be deleted."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if role.membership_set.exists() or role.company_memberships.exists():
                return Response(
                    {"detail": "Cannot delete a role currently assigned to employees."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            role_name = role.name
            role.delete()
            log_audit(
                company=company,
                user=request.user,
                action="role.deleted",
                target_model="Role",
                target_id=role_id,
                metadata={"name": role_name},
            )
            return Response(status=status.HTTP_204_NO_CONTENT)
