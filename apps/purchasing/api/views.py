import uuid
from datetime import timedelta
from decimal import Decimal
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.models import Product, ProductVariant
from apps.inventory.models import BranchInventory, StockMovement
from apps.inventory.services import adjust_branch_stock, receive_stock_batch
from apps.permissions.services import (
    get_company_and_membership,
    require_branch_permission,
    require_company_permission,
)
from apps.purchasing.api.serializer import (
    CreatePurchaseOrderSerializer,
    ProductPriceHistorySerializer,
    PurchaseOrderSerializer,
    ReceivePurchaseOrderSerializer,
    SupplierPaymentSerializer,
    SupplierSerializer,
)
from apps.purchasing.models import (
    ProductPriceHistory,
    PurchaseOrder,
    PurchaseOrderItem,
    Supplier,
    SupplierPayment,
    SupplierProduct,
)
from apps.sales.models import SaleItem


class CompanySuppliersView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=SupplierSerializer(many=True), tags=["Purchasing & Suppliers"])
    def get(self, request, company_id):
        company, _ = get_company_and_membership(request.user, company_id)
        suppliers = Supplier.objects.filter(company=company).order_by("name")
        return Response(SupplierSerializer(suppliers, many=True).data)

    @extend_schema(request=SupplierSerializer, responses=SupplierSerializer, tags=["Purchasing & Suppliers"])
    def post(self, request, company_id):
        company, _ = require_company_permission(request.user, company_id, "inventory.receive")
        serializer = SupplierSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        supplier = serializer.save(company=company)
        return Response(SupplierSerializer(supplier).data, status=status.HTTP_201_CREATED)


class SupplierDetailView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=SupplierSerializer, tags=["Purchasing & Suppliers"])
    def get(self, request, supplier_id):
        supplier = Supplier.objects.filter(id=supplier_id).first()
        if not supplier:
            return Response({"detail": "Supplier not found."}, status=status.HTTP_404_NOT_FOUND)
        get_company_and_membership(request.user, supplier.company_id)
        return Response(SupplierSerializer(supplier).data)

    @extend_schema(request=SupplierSerializer, responses=SupplierSerializer, tags=["Purchasing & Suppliers"])
    def patch(self, request, supplier_id):
        supplier = Supplier.objects.filter(id=supplier_id).first()
        if not supplier:
            return Response({"detail": "Supplier not found."}, status=status.HTTP_404_NOT_FOUND)
        require_company_permission(request.user, supplier.company_id, "inventory.receive")
        serializer = SupplierSerializer(supplier, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        supplier = serializer.save()
        return Response(SupplierSerializer(supplier).data)


class SupplierPaymentsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=SupplierPaymentSerializer(many=True), tags=["Purchasing & Suppliers"])
    def get(self, request, supplier_id):
        supplier = Supplier.objects.filter(id=supplier_id).first()
        if not supplier:
            return Response({"detail": "Supplier not found."}, status=status.HTTP_404_NOT_FOUND)
        require_company_permission(request.user, supplier.company_id, "report.view_company")
        payments = SupplierPayment.objects.filter(supplier=supplier).order_by("-paid_at")
        return Response(SupplierPaymentSerializer(payments, many=True).data)

    @extend_schema(request=SupplierPaymentSerializer, responses=SupplierPaymentSerializer, tags=["Purchasing & Suppliers"])
    def post(self, request, supplier_id):
        supplier = Supplier.objects.filter(id=supplier_id).first()
        if not supplier:
            return Response({"detail": "Supplier not found."}, status=status.HTTP_404_NOT_FOUND)
        require_company_permission(request.user, supplier.company_id, "inventory.receive")
        serializer = SupplierPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        po = serializer.validated_data.get("purchase_order")
        if po and po.supplier_id != supplier.id:
            return Response({"detail": "Purchase order does not belong to this supplier."}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            payment = serializer.save(company=supplier.company, supplier=supplier, recorded_by=request.user)
            if po:
                po.amount_paid += payment.amount
                po.save(update_fields=["amount_paid", "updated_at"])
        return Response(SupplierPaymentSerializer(payment).data, status=status.HTTP_201_CREATED)


class BranchPurchaseOrdersView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=PurchaseOrderSerializer(many=True), tags=["Purchasing & Suppliers"])
    def get(self, request, branch_id):
        branch, _, _ = require_branch_permission(request.user, branch_id, "inventory.view")
        orders = (
            PurchaseOrder.objects.filter(branch=branch)
            .select_related("supplier")
            .prefetch_related("items__product")
        )
        return Response(PurchaseOrderSerializer(orders, many=True).data)

    @extend_schema(request=CreatePurchaseOrderSerializer, responses=PurchaseOrderSerializer, tags=["Purchasing & Suppliers"])
    def post(self, request, branch_id):
        branch, _, _ = require_branch_permission(request.user, branch_id, "inventory.receive")
        serializer = CreatePurchaseOrderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        supplier = Supplier.objects.filter(id=data["supplier_id"], company=branch.company).first()
        if not supplier:
            return Response({"detail": "Supplier not found in this company."}, status=status.HTTP_404_NOT_FOUND)

        with transaction.atomic():
            po = PurchaseOrder.objects.create(
                company=branch.company,
                branch=branch,
                supplier=supplier,
                reference=f"PO-{uuid.uuid4().hex[:10].upper()}",
                expected_delivery_date=data.get("expected_delivery_date"),
                notes=data.get("notes", ""),
                created_by=request.user,
            )
            total_cost = Decimal("0.00")
            for entry in data["items"]:
                product = Product.objects.filter(id=entry["product_id"], company=branch.company).first()
                if not product:
                    return Response({"detail": "Product not found in company."}, status=status.HTTP_404_NOT_FOUND)
                variant = None
                if entry.get("variant_id"):
                    variant = ProductVariant.objects.filter(id=entry["variant_id"], product=product).first()
                line_total = (entry["ordered_qty"] * entry["unit_cost"]).quantize(Decimal("0.01"))
                total_cost += line_total
                PurchaseOrderItem.objects.create(
                    purchase_order=po,
                    product=product,
                    variant=variant,
                    ordered_qty=entry["ordered_qty"],
                    unit_cost=entry["unit_cost"],
                    line_total=line_total,
                )
            po.total_cost = total_cost
            po.save(update_fields=["total_cost"])

        po.refresh_from_db()
        return Response(PurchaseOrderSerializer(po).data, status=status.HTTP_201_CREATED)


class ReceivePurchaseOrderView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=ReceivePurchaseOrderSerializer, responses=PurchaseOrderSerializer, tags=["Purchasing & Suppliers"])
    def post(self, request, po_id):
        po = (
            PurchaseOrder.objects.select_related("branch", "supplier")
            .prefetch_related("items__product", "items__variant")
            .filter(id=po_id)
            .first()
        )
        if not po:
            return Response({"detail": "Purchase order not found."}, status=status.HTTP_404_NOT_FOUND)
        require_branch_permission(request.user, po.branch_id, "inventory.receive")
        if po.status in (PurchaseOrder.Status.RECEIVED, PurchaseOrder.Status.CANCELLED):
            return Response({"detail": "Purchase order is already closed."}, status=status.HTTP_400_BAD_REQUEST)

        serializer = ReceivePurchaseOrderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            item_map = {str(i.id): i for i in po.items.all()}
            for entry in serializer.validated_data["items"]:
                po_item = item_map.get(str(entry["po_item_id"]))
                if not po_item:
                    return Response({"detail": "PO item not found."}, status=status.HTTP_404_NOT_FOUND)
                qty = entry["received_qty"]
                if qty <= Decimal("0") or po_item.received_qty + qty > po_item.ordered_qty:
                    return Response(
                        {"detail": f"Invalid received quantity for {po_item.product.name}."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                batch_num = entry.get("batch_number", "").strip()
                if batch_num or entry.get("expiration_date") or po_item.product.track_expiration:
                    receive_stock_batch(
                        branch=po.branch,
                        product=po_item.product,
                        variant=po_item.variant,
                        batch_number=batch_num or f"{po.reference}-{str(po_item.id)[:4].upper()}",
                        quantity=qty,
                        expiration_date=entry.get("expiration_date"),
                        cost_price=po_item.unit_cost,
                        performed_by=request.user,
                        reference=po.reference,
                        reason=f"PO received from {po.supplier.name}",
                    )
                else:
                    adjust_branch_stock(
                        branch=po.branch,
                        product=po_item.product,
                        variant=po_item.variant,
                        quantity_delta=qty,
                        movement_type=StockMovement.MovementType.PURCHASE,
                        performed_by=request.user,
                        reference=po.reference,
                        reason=f"PO received from {po.supplier.name}",
                    )

                SupplierProduct.objects.update_or_create(
                    supplier=po.supplier,
                    product=po_item.product,
                    defaults={"last_cost_price": po_item.unit_cost},
                )
                po_item.received_qty += qty
                po_item.save(update_fields=["received_qty"])

            all_received = all(i.received_qty >= i.ordered_qty for i in po.items.all())
            po.status = PurchaseOrder.Status.RECEIVED if all_received else PurchaseOrder.Status.PARTIALLY_RECEIVED
            po.save(update_fields=["status", "updated_at"])

        po.refresh_from_db()
        return Response(PurchaseOrderSerializer(po).data)


class ProductPriceHistoryView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=ProductPriceHistorySerializer(many=True), tags=["Purchasing & Suppliers"])
    def get(self, request, company_id, product_id):
        company, _ = require_company_permission(request.user, company_id, "product.view")
        history = ProductPriceHistory.objects.filter(company=company, product_id=product_id).select_related("changed_by")
        return Response(ProductPriceHistorySerializer(history, many=True).data)


class BranchReorderSuggestionsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=list, tags=["Purchasing & Suppliers"])
    def get(self, request, branch_id):
        branch, _, _ = require_branch_permission(request.user, branch_id, "inventory.view")
        month_ago = timezone.now() - timedelta(days=30)

        sales_by_product = {
            row["product_id"]: row["qty"] or Decimal("0.000")
            for row in SaleItem.objects.filter(
                sale__branch=branch, sale__created_at__gte=month_ago
            )
            .values("product_id")
            .annotate(qty=Sum("quantity"))
        }

        suggestions = []
        for inv in BranchInventory.objects.filter(branch=branch).select_related("product", "variant"):
            sold_30d = sales_by_product.get(inv.product_id, Decimal("0.000"))
            if inv.is_low_stock:
                target = max(inv.effective_min_stock * 2, sold_30d)
                recommended_qty = max(target - inv.quantity, inv.effective_min_stock)
                suggestions.append(
                    {
                        "product_id": str(inv.product_id),
                        "product_name": inv.product.name,
                        "current_quantity": str(inv.quantity),
                        "min_stock_level": str(inv.effective_min_stock),
                        "sold_last_30_days": str(sold_30d),
                        "recommended_order_quantity": str(recommended_qty.quantize(Decimal("0.001"))),
                    }
                )
        return Response(suggestions)
