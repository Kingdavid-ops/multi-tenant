from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.audit.services import log_audit
from apps.catalog.models import Product, ProductVariant
from apps.inventory.api.serializer import (
    BranchInventorySerializer,
    StockAdjustmentSerializer,
    StockMovementSerializer,
)
from apps.inventory.models import BranchInventory, StockMovement
from apps.inventory.services import adjust_branch_stock
from apps.permissions.services import require_branch_permission


@extend_schema(responses=BranchInventorySerializer(many=True), tags=["Inventory"])
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def branch_inventory_list(request, branch_id):
    branch, _, _ = require_branch_permission(request.user, branch_id, "inventory.view")
    qs = BranchInventory.objects.filter(branch=branch).select_related("product", "variant")

    search = request.query_params.get("search", "").strip()
    if search:
        qs = qs.filter(Q(product__name__icontains=search) | Q(product__sku__icontains=search))

    items = list(qs.order_by("product__name"))
    low_stock_only = request.query_params.get("low_stock")
    if low_stock_only and low_stock_only.lower() == "true":
        items = [item for item in items if item.is_low_stock]

    return Response(BranchInventorySerializer(items, many=True).data)


@extend_schema(request=StockAdjustmentSerializer, responses=BranchInventorySerializer, tags=["Inventory"])
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def branch_stock_adjust(request, branch_id):
    serializer = StockAdjustmentSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data

    required_perm = (
        "inventory.receive"
        if data["movement_type"] == StockMovement.MovementType.PURCHASE
        else "inventory.adjust"
    )
    branch, _, _ = require_branch_permission(request.user, branch_id, required_perm)

    product = Product.objects.filter(id=data["product_id"], company=branch.company).first()
    if not product:
        return Response({"detail": "Product not found in this company."}, status=status.HTTP_404_NOT_FOUND)

    variant = None
    if data.get("variant_id"):
        variant = ProductVariant.objects.filter(id=data["variant_id"], product=product).first()
        if not variant:
            return Response({"detail": "Variant not found for this product."}, status=status.HTTP_404_NOT_FOUND)

    if not product.allow_fractional_quantity and data["quantity_delta"] % 1 != 0:
        return Response(
            {"detail": "Fractional quantities are not enabled for this product."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    inv, _ = adjust_branch_stock(
        branch=branch,
        product=product,
        variant=variant,
        quantity_delta=data["quantity_delta"],
        movement_type=data["movement_type"],
        performed_by=request.user,
        reference=data.get("reference", ""),
        reason=data.get("reason", ""),
    )

    update_fields = []
    if "selling_price_override" in data:
        inv.selling_price_override = data["selling_price_override"]
        update_fields.append("selling_price_override")
    if "min_stock_level_override" in data:
        inv.min_stock_level_override = data["min_stock_level_override"]
        update_fields.append("min_stock_level_override")
    if update_fields:
        inv.save(update_fields=update_fields)

    log_audit(
        company=branch.company,
        branch=branch,
        user=request.user,
        action="stock.adjusted",
        target_model="BranchInventory",
        target_id=inv.id,
        metadata={
            "product": product.name,
            "movement_type": data["movement_type"],
            "delta": str(data["quantity_delta"]),
            "new_quantity": str(inv.quantity),
            "reason": data.get("reason", ""),
        },
    )
    return Response(BranchInventorySerializer(inv).data, status=status.HTTP_200_OK)


@extend_schema(responses=StockMovementSerializer(many=True), tags=["Inventory"])
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def branch_stock_movements(request, branch_id):
    branch, _, _ = require_branch_permission(request.user, branch_id, "inventory.view")
    qs = (
        StockMovement.objects.filter(branch=branch)
        .select_related("product", "variant", "performed_by")
        .order_by("-created_at")
    )
    product_id = request.query_params.get("product")
    if product_id:
        qs = qs.filter(product_id=product_id)
    return Response(StockMovementSerializer(qs[:200], many=True).data)
