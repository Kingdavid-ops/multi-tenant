from datetime import timedelta
from decimal import Decimal
from django.db import transaction
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Sum
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import log_audit
from apps.branches.api.serializer import (
    AssignBranchEmployeeSerializer,
    BranchAssignmentResponseSerializer,
    BranchSerializer,
    BranchUpdateSerializer,
)
from apps.branches.models import Branch, Membership as BranchMembership
from apps.companies.models import Membership as CompanyMembership
from apps.inventory.models import BranchInventory
from apps.permissions.models import Role
from apps.permissions.services import (
    get_branch_and_access,
    get_company_and_membership,
    require_branch_permission,
    require_company_permission,
)
from apps.sales.models import Sale, SaleItem


class BranchListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=BranchSerializer(many=True), tags=["Branches"])
    def get(self, request):
        company_id = request.query_params.get("company")
        if company_id:
            company_obj, membership = get_company_and_membership(request.user, company_id)
            qs = Branch.objects.filter(company=company_obj)
            if not membership.is_owner:
                assigned_ids = BranchMembership.objects.filter(
                    membership=membership,
                    is_active=True,
                    role__company_id=company_obj.id,
                    role__scope=Role.Scope.BRANCH,
                ).values_list("branch_id", flat=True)
                qs = qs.filter(id__in=assigned_ids)
            return Response(BranchSerializer(qs.order_by("name"), many=True).data)

        active_memberships = CompanyMembership.objects.filter(
            user=request.user, status=CompanyMembership.Status.ACTIVE
        )
        owner_company_ids = active_memberships.filter(is_owner=True).values_list("company_id", flat=True)
        assigned_branch_ids = BranchMembership.objects.filter(
            membership__in=active_memberships.filter(is_owner=False),
            is_active=True,
            role__company_id=F("membership__company_id"),
            role__scope=Role.Scope.BRANCH,
        ).values_list("branch_id", flat=True)

        qs = (
            Branch.objects.filter(company_id__in=owner_company_ids)
            | Branch.objects.filter(id__in=assigned_branch_ids)
        ).distinct().order_by("name")
        return Response(BranchSerializer(qs, many=True).data)

    @extend_schema(request=BranchSerializer, responses=BranchSerializer, tags=["Branches"])
    def post(self, request):
        serializer = BranchSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        company_obj = serializer.validated_data["company"]
        require_company_permission(request.user, company_obj.id, "branch.manage")

        branch_obj = serializer.save()
        log_audit(
            company=company_obj,
            branch=branch_obj,
            user=request.user,
            action="branch.created",
            target_model="Branch",
            target_id=branch_obj.id,
            metadata={"name": branch_obj.name},
        )
        return Response(BranchSerializer(branch_obj).data, status=status.HTTP_201_CREATED)


class BranchDetailView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=BranchSerializer, tags=["Branches"])
    def get(self, request, branch_id):
        branch_obj, _, _ = get_branch_and_access(request.user, branch_id)
        return Response(BranchSerializer(branch_obj).data)

    @extend_schema(request=BranchUpdateSerializer, responses=BranchSerializer, tags=["Branches"])
    def patch(self, request, branch_id):
        branch_obj, _, _ = require_branch_permission(request.user, branch_id, "branch.manage")
        serializer = BranchUpdateSerializer(branch_obj, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        branch_obj = serializer.save()
        log_audit(
            company=branch_obj.company,
            branch=branch_obj,
            user=request.user,
            action="branch.updated",
            target_model="Branch",
            target_id=branch_obj.id,
            metadata={"is_active": branch_obj.is_active, "name": branch_obj.name},
        )
        return Response(BranchSerializer(branch_obj).data)


class AssignBranchEmployeeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        request=AssignBranchEmployeeSerializer,
        responses=BranchAssignmentResponseSerializer,
        tags=["Branches"],
    )
    def post(self, request, branch_id):
        branch_obj, _, _ = require_branch_permission(request.user, branch_id, "employee.manage")
        serializer = AssignBranchEmployeeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        company_membership = CompanyMembership.objects.filter(
            id=serializer.validated_data["membership_id"],
            company=branch_obj.company,
            status=CompanyMembership.Status.ACTIVE,
        ).first()
        if not company_membership:
            return Response(
                {"detail": "Active company membership not found for this branch's company."},
                status=status.HTTP_404_NOT_FOUND,
            )

        with transaction.atomic():
            role = (
                Role.objects.select_for_update()
                .filter(
                    id=serializer.validated_data["role_id"],
                    company=branch_obj.company,
                    scope=Role.Scope.BRANCH,
                )
                .first()
            )
            if not role:
                return Response(
                    {"detail": "Role not found or does not have branch scope in this company."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            update_defaults = {"role": role}
            if "is_active" in serializer.validated_data:
                update_defaults["is_active"] = serializer.validated_data["is_active"]

            assignment, _ = BranchMembership.objects.update_or_create(
                membership=company_membership,
                branch=branch_obj,
                defaults=update_defaults,
                create_defaults={
                    "role": role,
                    "is_active": serializer.validated_data.get("is_active", True),
                },
            )
            log_audit(
                company=branch_obj.company,
                branch=branch_obj,
                user=request.user,
                action="branch.employee_assigned",
                target_model="BranchMembership",
                target_id=assignment.id,
                metadata={"membership_id": company_membership.id, "role": role.name},
            )
        return Response(BranchAssignmentResponseSerializer(assignment).data, status=status.HTTP_200_OK)


class BranchReportSummaryView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=dict, tags=["Reports & Dashboard"])
    def get(self, request, branch_id):
        branch_obj, _, _ = require_branch_permission(request.user, branch_id, "report.view_branch")
        now = timezone.now()
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        week_start = now - timedelta(days=7)
        month_start = now - timedelta(days=30)

        completed_sales = Sale.objects.filter(branch=branch_obj, status=Sale.Status.COMPLETED)

        def _window_stats(qs):
            agg = qs.aggregate(revenue=Sum("total_amount"), count=Count("id"))
            return {
                "revenue": str(agg["revenue"] or Decimal("0.00")),
                "sales_count": agg["count"] or 0,
            }

        cost_expr = ExpressionWrapper(
            F("purchase_price_snapshot") * F("quantity"),
            output_field=DecimalField(max_digits=16, decimal_places=2),
        )
        items_agg = SaleItem.objects.filter(sale__in=completed_sales).aggregate(
            total_line=Sum("line_total"),
            total_cost=Sum(cost_expr),
        )
        gross_profit = (items_agg["total_line"] or Decimal("0.00")) - (
            items_agg["total_cost"] or Decimal("0.00")
        )

        inv_qs = BranchInventory.objects.filter(branch=branch_obj).select_related("product", "variant")
        inv_retail_value = Decimal("0.00")
        low_stock = []
        for inv in inv_qs:
            inv_retail_value += (inv.quantity * inv.effective_selling_price).quantize(Decimal("0.01"))
            if inv.is_low_stock:
                low_stock.append(
                    {
                        "product_id": str(inv.product_id),
                        "product_name": inv.product.name,
                        "quantity": str(inv.quantity),
                        "min_stock_level": str(inv.effective_min_stock),
                    }
                )

        top_products = list(
            SaleItem.objects.filter(sale__in=completed_sales)
            .values("product_id", "product_name")
            .annotate(units_sold=Sum("quantity"), revenue=Sum("line_total"))
            .order_by("-units_sold")[:10]
        )
        for p in top_products:
            p["product_id"] = str(p["product_id"])
            p["units_sold"] = str(p["units_sold"])
            p["revenue"] = str(p["revenue"])

        return Response(
            {
                "branch_id": str(branch_obj.id),
                "branch_name": branch_obj.name,
                "daily_sales": _window_stats(completed_sales.filter(created_at__gte=today_start)),
                "weekly_sales": _window_stats(completed_sales.filter(created_at__gte=week_start)),
                "monthly_sales": _window_stats(completed_sales.filter(created_at__gte=month_start)),
                "all_time_sales": _window_stats(completed_sales),
                "estimated_gross_profit": str(gross_profit),
                "current_inventory_value": str(inv_retail_value),
                "low_stock_products": low_stock,
                "top_products": top_products,
            }
        )
