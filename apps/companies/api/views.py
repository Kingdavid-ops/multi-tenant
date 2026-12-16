import uuid
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Q, Sum
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.models import AuditLog
from apps.audit.services import log_audit
from apps.branches.models import Branch, Membership as BranchMembership
from apps.branding.models import CompanyBranding, UserAppearancePreference
from apps.catalog.models import Product
from apps.companies.api.serializer import (
    CompanySerializer,
    EmployeeMembershipSerializer,
    InviteEmployeeSerializer,
    MembershipSerializer,
)
from apps.companies.models import Company, Membership
from apps.inventory.models import BranchInventory
from apps.permissions.models import Role
from apps.permissions.services import (
    get_company_and_membership,
    provision_company_roles,
    require_company_permission,
    require_owner,
    revoke_user_tokens,
)
from apps.sales.models import Sale, SaleItem

User = get_user_model()


class CompanyListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=MembershipSerializer(many=True), tags=["Companies"])
    def get(self, request):
        memberships = (
            request.user.company_memberships.select_related("company")
            .filter(status=Membership.Status.ACTIVE)
        )
        return Response(MembershipSerializer(memberships, many=True).data)

    @extend_schema(request=CompanySerializer, responses=CompanySerializer, tags=["Companies"])
    def post(self, request):
        serializer = CompanySerializer(data=request.data)

        if serializer.is_valid():
            with transaction.atomic():
                company_obj = serializer.save()

                Membership.objects.create(
                    user=request.user,
                    company=company_obj,
                    is_owner=True,
                    status=Membership.Status.ACTIVE,
                )
                provision_company_roles(company_obj)
                CompanyBranding.objects.get_or_create(company=company_obj)
                log_audit(
                    company=company_obj,
                    user=request.user,
                    action="company.created",
                    target_model="Company",
                    target_id=company_obj.id,
                    metadata={"name": company_obj.name},
                )

            return Response(
                CompanySerializer(company_obj).data,
                status=status.HTTP_201_CREATED,
            )

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST,
        )


class CompanyDetailView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=CompanySerializer, tags=["Companies"])
    def get(self, request, company_id):
        company_obj, _ = get_company_and_membership(request.user, company_id)
        return Response(CompanySerializer(company_obj).data)

    @extend_schema(request=CompanySerializer, responses=CompanySerializer, tags=["Companies"])
    def patch(self, request, company_id):
        company_obj, _ = require_owner(request.user, company_id)
        serializer = CompanySerializer(company_obj, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        company_obj = serializer.save()
        log_audit(
            company=company_obj,
            user=request.user,
            action="company.updated",
            target_model="Company",
            target_id=company_obj.id,
        )
        return Response(CompanySerializer(company_obj).data)


class CompanyEmployeeListView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=EmployeeMembershipSerializer(many=True), tags=["Employees"])
    def get(self, request, company_id):
        company_obj, requester_membership = require_company_permission(
            request.user, company_id, "employee.view"
        )
        memberships = (
            Membership.objects.filter(company=company_obj)
            .select_related("user", "role")
            .prefetch_related("membership_set__branch", "membership_set__role")
            .order_by("-created_at")
        )
        if not requester_membership.is_owner:
            requester_branch_ids = BranchMembership.objects.filter(
                membership=requester_membership,
                is_active=True,
                role__company_id=company_obj.id,
                role__scope=Role.Scope.BRANCH,
            ).values_list("branch_id", flat=True)
            active_member_ids = BranchMembership.objects.filter(
                branch_id__in=requester_branch_ids,
                is_active=True,
            ).values_list("membership_id", flat=True)
            memberships = memberships.filter(id__in=active_member_ids).distinct()
        return Response(EmployeeMembershipSerializer(memberships, many=True).data)


class InviteEmployeeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=InviteEmployeeSerializer, responses=EmployeeMembershipSerializer, tags=["Employees"])
    def post(self, request, company_id):
        company_obj, requester_membership = require_company_permission(
            request.user, company_id, "employee.manage"
        )
        serializer = InviteEmployeeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        if data.get("company_role_id") and not requester_membership.is_owner:
            return Response(
                {"detail": "Only the company owner can assign company-scoped roles."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if data.get("branch_ids"):
            branches = list(Branch.objects.filter(id__in=data["branch_ids"], company=company_obj))
            if len(branches) != len(set(data["branch_ids"])):
                return Response(
                    {"detail": "One or more branches do not belong to this company."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        else:
            branches = []

        if not requester_membership.is_owner:
            allowed_branch_ids = set(
                BranchMembership.objects.filter(
                    membership=requester_membership,
                    is_active=True,
                    role__company_id=company_obj.id,
                    role__scope=Role.Scope.BRANCH,
                ).values_list("branch_id", flat=True)
            )
            if not set(b.id for b in branches).issubset(allowed_branch_ids):
                return Response(
                    {"detail": "You can only assign employees to branches you manage."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        email = data["email"].strip().lower()
        name_parts = data["full_name"].strip().split(None, 1)
        first_name = name_parts[0]
        last_name = name_parts[1] if len(name_parts) > 1 else ""

        with transaction.atomic():
            company_role = None
            if data.get("company_role_id"):
                company_role = (
                    Role.objects.select_for_update()
                    .filter(
                        id=data["company_role_id"],
                        company=company_obj,
                        scope=Role.Scope.COMPANY,
                    )
                    .first()
                )
                if not company_role:
                    return Response(
                        {"detail": "Company role not found or does not have company scope in this company."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

            branch_role = None
            if branches:
                branch_role = (
                    Role.objects.select_for_update()
                    .filter(
                        id=data["role_id"],
                        company=company_obj,
                        scope=Role.Scope.BRANCH,
                    )
                    .first()
                )
                if not branch_role:
                    return Response(
                        {"detail": "Branch role not found or does not have branch scope in this company."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

            user = User.objects.filter(email__iexact=email).first()
            if not user:
                base_username = email.split("@")[0][:120]
                username = base_username
                if User.objects.filter(username=username).exists():
                    username = f"{base_username}_{uuid.uuid4().hex[:6]}"
                raw_password = data.get("password") or uuid.uuid4().hex
                user = User.objects.create_user(
                    username=username,
                    email=email,
                    password=raw_password,
                    first_name=first_name,
                    last_name=last_name,
                    phone_number=data.get("phone_number", ""),
                )
                UserAppearancePreference.objects.get_or_create(user=user)

            membership, created = Membership.objects.get_or_create(
                user=user,
                company=company_obj,
                defaults={
                    "is_owner": False,
                    "role": company_role,
                    "status": Membership.Status.ACTIVE,
                },
            )
            update_fields = []
            if not created and membership.status == Membership.Status.REMOVED:
                membership.status = Membership.Status.ACTIVE
                membership.role = company_role
                update_fields.extend(["status", "role"])
            elif not created and company_role is not None and membership.role_id != company_role.id:
                membership.role = company_role
                update_fields.append("role")
            if update_fields:
                membership.save(update_fields=update_fields)

            for branch_obj in branches:
                BranchMembership.objects.update_or_create(
                    membership=membership,
                    branch=branch_obj,
                    defaults={"role": branch_role},
                    create_defaults={"role": branch_role, "is_active": True},
                )

            log_audit(
                company=company_obj,
                user=request.user,
                action="employee.invited",
                target_model="Membership",
                target_id=membership.id,
                metadata={
                    "employee_email": email,
                    "company_role": company_role.name if company_role else None,
                    "branch_role": branch_role.name if branch_role else None,
                    "branch_ids": [str(b.id) for b in branches],
                },
            )

        return Response(EmployeeMembershipSerializer(membership).data, status=status.HTTP_201_CREATED)


class EmployeeStatusUpdateView(APIView):
    permission_classes = [IsAuthenticated]
    target_status = None
    audit_action = None

    @extend_schema(responses=EmployeeMembershipSerializer, tags=["Employees"])
    def post(self, request, company_id, membership_id):
        company_obj, _ = require_owner(request.user, company_id)
        membership = (
            Membership.objects.select_related("user")
            .filter(id=membership_id, company=company_obj)
            .first()
        )
        if not membership:
            return Response({"detail": "Employee membership not found."}, status=status.HTTP_404_NOT_FOUND)
        if membership.is_owner:
            return Response({"detail": "Cannot modify owner membership status."}, status=status.HTTP_400_BAD_REQUEST)

        membership.status = self.target_status
        membership.save(update_fields=["status"])

        if self.target_status in (Membership.Status.SUSPENDED, Membership.Status.REMOVED):
            revoke_user_tokens(membership.user)

        log_audit(
            company=company_obj,
            user=request.user,
            action=self.audit_action,
            target_model="Membership",
            target_id=membership.id,
            metadata={"employee_email": membership.user.email, "new_status": self.target_status},
        )
        return Response(EmployeeMembershipSerializer(membership).data)


class SuspendEmployeeView(EmployeeStatusUpdateView):
    target_status = Membership.Status.SUSPENDED
    audit_action = "employee.suspended"


class ReactivateEmployeeView(EmployeeStatusUpdateView):
    target_status = Membership.Status.ACTIVE
    audit_action = "employee.reactivated"


class RemoveEmployeeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=["Employees"])
    def delete(self, request, company_id, membership_id):
        company_obj, _ = require_owner(request.user, company_id)
        membership = (
            Membership.objects.select_related("user")
            .filter(id=membership_id, company=company_obj)
            .first()
        )
        if not membership:
            return Response({"detail": "Employee membership not found."}, status=status.HTTP_404_NOT_FOUND)
        if membership.is_owner:
            return Response({"detail": "Cannot remove the company owner."}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            membership.status = Membership.Status.REMOVED
            membership.role = None
            membership.save(update_fields=["status", "role"])
            BranchMembership.objects.filter(membership=membership).delete()
            revoke_user_tokens(membership.user)
            log_audit(
                company=company_obj,
                user=request.user,
                action="employee.removed",
                target_model="Membership",
                target_id=membership.id,
                metadata={"employee_email": membership.user.email},
            )
        return Response(status=status.HTTP_204_NO_CONTENT)


class CompanyDashboardView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=dict, tags=["Reports & Dashboard"])
    def get(self, request, company_id):
        company_obj, _ = require_company_permission(
            request.user, company_id, "report.view_company"
        )

        completed_sales = Sale.objects.filter(
            company=company_obj, status=Sale.Status.COMPLETED
        )
        sales_agg = completed_sales.aggregate(
            total_revenue=Sum("total_amount"),
            total_sales=Count("id"),
        )
        total_revenue = sales_agg["total_revenue"] or Decimal("0.00")
        total_sales = sales_agg["total_sales"] or 0

        cost_expr = ExpressionWrapper(
            F("purchase_price_snapshot") * F("quantity"),
            output_field=DecimalField(max_digits=16, decimal_places=2),
        )
        items_agg = SaleItem.objects.filter(sale__in=completed_sales).aggregate(
            total_line=Sum("line_total"),
            total_cost=Sum(cost_expr),
        )
        estimated_gross_profit = (items_agg["total_line"] or Decimal("0.00")) - (
            items_agg["total_cost"] or Decimal("0.00")
        )

        total_products = Product.objects.filter(company=company_obj, is_active=True).count()
        inventory_items = BranchInventory.objects.filter(
            branch__company=company_obj
        ).select_related("product", "variant", "branch")

        total_inventory_cost_value = Decimal("0.00")
        total_inventory_retail_value = Decimal("0.00")
        low_stock_products = []
        for inv in inventory_items:
            total_inventory_cost_value += (inv.quantity * inv.product.purchase_price).quantize(
                Decimal("0.01")
            )
            total_inventory_retail_value += (inv.quantity * inv.effective_selling_price).quantize(
                Decimal("0.01")
            )
            if inv.is_low_stock:
                low_stock_products.append(
                    {
                        "branch_id": str(inv.branch_id),
                        "branch_name": inv.branch.name,
                        "product_id": str(inv.product_id),
                        "product_name": inv.product.name,
                        "quantity": str(inv.quantity),
                        "min_stock_level": str(inv.effective_min_stock),
                    }
                )

        branch_perf = list(
            Branch.objects.filter(company=company_obj)
            .annotate(
                revenue=Sum(
                    "sales__total_amount",
                    filter=Q(sales__status=Sale.Status.COMPLETED),
                ),
                sales_count=Count(
                    "sales",
                    filter=Q(sales__status=Sale.Status.COMPLETED),
                ),
            )
            .values("id", "name", "is_active", "revenue", "sales_count")
        )
        for b in branch_perf:
            b["id"] = str(b["id"])
            b["revenue"] = b["revenue"] or Decimal("0.00")

        branch_perf_sorted = sorted(branch_perf, key=lambda x: x["revenue"], reverse=True)
        for b in branch_perf_sorted:
            b["revenue"] = str(b["revenue"])

        product_perf = list(
            SaleItem.objects.filter(sale__in=completed_sales)
            .values("product_id", "product_name")
            .annotate(units_sold=Sum("quantity"), revenue=Sum("line_total"))
            .order_by("-units_sold")
        )
        for p in product_perf:
            p["product_id"] = str(p["product_id"])
            p["units_sold"] = str(p["units_sold"])
            p["revenue"] = str(p["revenue"])

        recent_activities = list(
            AuditLog.objects.filter(company=company_obj)
            .select_related("user", "branch")[:15]
            .values("action", "target_model", "user__email", "branch__name", "created_at")
        )

        return Response(
            {
                "company_id": str(company_obj.id),
                "company_name": company_obj.name,
                "total_company_revenue": str(total_revenue),
                "total_sales": total_sales,
                "estimated_gross_profit": str(estimated_gross_profit),
                "total_products": total_products,
                "total_inventory_cost_value": str(total_inventory_cost_value),
                "total_inventory_retail_value": str(total_inventory_retail_value),
                "best_performing_branches": branch_perf_sorted[:5],
                "poor_performing_branches": list(reversed(branch_perf_sorted[-5:])) if branch_perf_sorted else [],
                "highest_selling_products": product_perf[:5],
                "lowest_selling_products": list(reversed(product_perf[-5:])) if product_perf else [],
                "low_stock_count": len(low_stock_products),
                "low_stock_products": low_stock_products[:20],
                "recent_activities": recent_activities,
            }
        )
