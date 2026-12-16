import uuid
from datetime import timedelta
from decimal import Decimal
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import log_audit
from apps.branches.models import Branch
from apps.catalog.models import Product, ProductVariant
from apps.inventory.api.serializer import (
    BranchInventorySerializer,
    BranchTransferSerializer,
    CreateBranchTransferSerializer,
    CreateInventoryLossSerializer,
    CreateStockCountSerializer,
    ExpirationAlertSerializer,
    InventoryLossSerializer,
    ReceiveBranchTransferSerializer,
    ReceiveStockBatchSerializer,
    StockAdjustmentSerializer,
    StockBatchSerializer,
    StockCountSerializer,
    StockMovementSerializer,
)
from apps.inventory.models import (
    BranchInventory,
    BranchTransfer,
    ExpirationAlert,
    InventoryLoss,
    StockBatch,
    StockCount,
    StockCountItem,
    StockMovement,
    TransferItem,
)
from apps.inventory.services import adjust_branch_stock, receive_stock_batch
from apps.permissions.services import (
    get_company_and_membership,
    require_branch_permission,
    require_company_permission,
)


class BranchInventoryListView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=BranchInventorySerializer(many=True), tags=["Inventory"])
    def get(self, request, branch_id):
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


class BranchStockAdjustView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=StockAdjustmentSerializer, responses=BranchInventorySerializer, tags=["Inventory"])
    def post(self, request, branch_id):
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


class BranchStockMovementsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=StockMovementSerializer(many=True), tags=["Inventory"])
    def get(self, request, branch_id):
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


# ---- Batches & Expiration ----

class BranchBatchesView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=StockBatchSerializer(many=True), tags=["Inventory Batches & Expiration"])
    def get(self, request, branch_id):
        branch, _, _ = require_branch_permission(request.user, branch_id, "inventory.view")
        batches = (
            StockBatch.objects.filter(branch=branch, quantity__gt=Decimal("0"))
            .select_related("product", "variant")
            .order_by("expiration_date", "received_at")
        )
        return Response(StockBatchSerializer(batches, many=True).data)

    @extend_schema(request=ReceiveStockBatchSerializer, responses=StockBatchSerializer, tags=["Inventory Batches & Expiration"])
    def post(self, request, branch_id):
        branch, _, _ = require_branch_permission(request.user, branch_id, "inventory.receive")
        serializer = ReceiveStockBatchSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        product = Product.objects.filter(id=data["product_id"], company=branch.company).first()
        if not product:
            return Response({"detail": "Product not found in this company."}, status=status.HTTP_404_NOT_FOUND)

        variant = None
        if data.get("variant_id"):
            variant = ProductVariant.objects.filter(id=data["variant_id"], product=product).first()
            if not variant:
                return Response({"detail": "Variant not found for this product."}, status=status.HTTP_404_NOT_FOUND)

        batch, _, _ = receive_stock_batch(
            branch=branch,
            product=product,
            variant=variant,
            batch_number=data["batch_number"],
            quantity=data["quantity"],
            expiration_date=data.get("expiration_date"),
            cost_price=data.get("cost_price"),
            performed_by=request.user,
            reference=data.get("reference", ""),
        )
        return Response(StockBatchSerializer(batch).data, status=status.HTTP_201_CREATED)


class ExpiringProductsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=list, tags=["Inventory Batches & Expiration"])
    def get(self, request, branch_id):
        branch, _, _ = require_branch_permission(request.user, branch_id, "inventory.view")
        try:
            warning_days = int(request.query_params.get("warning_days", 30))
        except ValueError:
            warning_days = 30

        today = timezone.localdate()
        warning_cutoff = today + timedelta(days=warning_days)

        batches = (
            StockBatch.objects.filter(
                branch=branch,
                quantity__gt=Decimal("0"),
                expiration_date__isnull=False,
            )
            .select_related("product", "variant")
            .order_by("expiration_date")
        )

        results = []
        for batch in batches:
            days_remaining = (batch.expiration_date - today).days
            if batch.expiration_date < today:
                color_status = "RED"
                label = "EXPIRED"
            elif batch.expiration_date <= warning_cutoff:
                color_status = "YELLOW"
                label = "EXPIRING SOON"
            else:
                color_status = "GREEN"
                label = "SAFE"

            results.append(
                {
                    "batch_id": str(batch.id),
                    "batch_number": batch.batch_number,
                    "product_id": str(batch.product_id),
                    "product_name": batch.product.name,
                    "variant_name": batch.variant.name if batch.variant else None,
                    "quantity": str(batch.quantity),
                    "expiration_date": batch.expiration_date.isoformat(),
                    "days_remaining": days_remaining,
                    "color_indicator": color_status,
                    "status_label": label,
                }
            )
        return Response(results)


class ExpirationAlertsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=ExpirationAlertSerializer(many=True), tags=["Inventory Batches & Expiration"])
    def get(self, request, branch_id):
        branch, _, _ = require_branch_permission(request.user, branch_id, "inventory.view")
        try:
            warning_days = int(request.query_params.get("warning_days", 30))
        except ValueError:
            warning_days = 30

        cutoff = timezone.localdate() + timedelta(days=warning_days)
        expiring_batches = StockBatch.objects.filter(
            branch=branch,
            quantity__gt=Decimal("0"),
            expiration_date__isnull=False,
            expiration_date__lte=cutoff,
        )
        for b in expiring_batches:
            ExpirationAlert.objects.get_or_create(
                company=branch.company,
                branch=branch,
                batch=b,
                defaults={"status": ExpirationAlert.Status.ACTIVE},
            )

        alerts = (
            ExpirationAlert.objects.filter(branch=branch)
            .exclude(status=ExpirationAlert.Status.RESOLVED)
            .select_related("batch", "batch__product", "branch")
        )
        return Response(ExpirationAlertSerializer(alerts, many=True).data)


class SnoozeExpirationAlertView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=ExpirationAlertSerializer, tags=["Inventory Batches & Expiration"])
    def post(self, request, alert_id):
        alert = ExpirationAlert.objects.select_related("branch").filter(id=alert_id).first()
        if not alert:
            return Response({"detail": "Alert not found."}, status=status.HTTP_404_NOT_FOUND)
        require_branch_permission(request.user, alert.branch_id, "inventory.view")
        hours = int(request.data.get("hours", 24))
        alert.status = ExpirationAlert.Status.SNOOZED
        alert.snoozed_until = timezone.now() + timedelta(hours=hours)
        alert.acknowledged_by = request.user
        alert.save(update_fields=["status", "snoozed_until", "acknowledged_by", "updated_at"])
        return Response(ExpirationAlertSerializer(alert).data)


class ResolveExpirationAlertView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=ExpirationAlertSerializer, tags=["Inventory Batches & Expiration"])
    def post(self, request, alert_id):
        alert = ExpirationAlert.objects.select_related("branch").filter(id=alert_id).first()
        if not alert:
            return Response({"detail": "Alert not found."}, status=status.HTTP_404_NOT_FOUND)
        require_branch_permission(request.user, alert.branch_id, "inventory.adjust")
        alert.status = ExpirationAlert.Status.RESOLVED
        alert.acknowledged_by = request.user
        alert.save(update_fields=["status", "acknowledged_by", "updated_at"])
        return Response(ExpirationAlertSerializer(alert).data)


# ---- Branch-to-Branch Transfers ----

class CompanyTransfersView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=BranchTransferSerializer(many=True), tags=["Stock Transfers"])
    def get(self, request, company_id):
        company, _ = get_company_and_membership(request.user, company_id)
        transfers = (
            BranchTransfer.objects.filter(company=company)
            .select_related("from_branch", "to_branch")
            .prefetch_related("items__product")
        )
        return Response(BranchTransferSerializer(transfers, many=True).data)

    @extend_schema(request=CreateBranchTransferSerializer, responses=BranchTransferSerializer, tags=["Stock Transfers"])
    def post(self, request, company_id):
        company, _ = require_company_permission(request.user, company_id, "inventory.adjust")
        serializer = CreateBranchTransferSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        if data["from_branch_id"] == data["to_branch_id"]:
            return Response({"detail": "Source and destination branches must differ."}, status=status.HTTP_400_BAD_REQUEST)

        from_branch = Branch.objects.filter(id=data["from_branch_id"], company=company).first()
        to_branch = Branch.objects.filter(id=data["to_branch_id"], company=company).first()
        if not from_branch or not to_branch:
            return Response({"detail": "Both branches must belong to this company."}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            transfer = BranchTransfer.objects.create(
                company=company,
                from_branch=from_branch,
                to_branch=to_branch,
                reference=f"TRF-{uuid.uuid4().hex[:10].upper()}",
                status=BranchTransfer.Status.REQUESTED,
                notes=data.get("notes", ""),
                requested_by=request.user,
            )
            for item in data["items"]:
                product = Product.objects.filter(id=item["product_id"], company=company).first()
                if not product:
                    return Response({"detail": "Product not found in this company."}, status=status.HTTP_404_NOT_FOUND)
                variant = None
                if item.get("variant_id"):
                    variant = ProductVariant.objects.filter(id=item["variant_id"], product=product).first()
                batch = None
                if item.get("batch_id"):
                    batch = StockBatch.objects.filter(id=item["batch_id"], branch=from_branch, product=product).first()
                TransferItem.objects.create(
                    transfer=transfer,
                    product=product,
                    variant=variant,
                    batch=batch,
                    requested_qty=item["requested_qty"],
                )

        transfer.refresh_from_db()
        return Response(BranchTransferSerializer(transfer).data, status=status.HTTP_201_CREATED)


class ApproveTransferView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=BranchTransferSerializer, tags=["Stock Transfers"])
    def post(self, request, transfer_id):
        transfer = BranchTransfer.objects.filter(id=transfer_id).first()
        if not transfer:
            return Response({"detail": "Transfer not found."}, status=status.HTTP_404_NOT_FOUND)
        require_company_permission(request.user, transfer.company_id, "inventory.adjust")
        if transfer.status != BranchTransfer.Status.REQUESTED:
            return Response({"detail": "Only requested transfers can be approved."}, status=status.HTTP_400_BAD_REQUEST)

        transfer.status = BranchTransfer.Status.APPROVED
        transfer.approved_by = request.user
        transfer.save(update_fields=["status", "approved_by", "updated_at"])
        return Response(BranchTransferSerializer(transfer).data)


class DispatchTransferView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=BranchTransferSerializer, tags=["Stock Transfers"])
    def post(self, request, transfer_id):
        transfer = BranchTransfer.objects.prefetch_related("items__product", "items__variant").filter(id=transfer_id).first()
        if not transfer:
            return Response({"detail": "Transfer not found."}, status=status.HTTP_404_NOT_FOUND)
        require_branch_permission(request.user, transfer.from_branch_id, "inventory.adjust")
        if transfer.status not in (BranchTransfer.Status.REQUESTED, BranchTransfer.Status.APPROVED):
            return Response({"detail": "Transfer cannot be dispatched from its current status."}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            for item in transfer.items.all():
                adjust_branch_stock(
                    branch=transfer.from_branch,
                    product=item.product,
                    variant=item.variant,
                    quantity_delta=-item.requested_qty,
                    movement_type=StockMovement.MovementType.TRANSFER_OUT,
                    performed_by=request.user,
                    reference=transfer.reference,
                    reason=f"Transfer to {transfer.to_branch.name}",
                )
                item.dispatched_qty = item.requested_qty
                item.save(update_fields=["dispatched_qty"])
            transfer.status = BranchTransfer.Status.DISPATCHED
            transfer.save(update_fields=["status", "updated_at"])

        return Response(BranchTransferSerializer(transfer).data)


class ReceiveTransferView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=ReceiveBranchTransferSerializer, responses=BranchTransferSerializer, tags=["Stock Transfers"])
    def post(self, request, transfer_id):
        transfer = BranchTransfer.objects.prefetch_related("items__product", "items__variant").filter(id=transfer_id).first()
        if not transfer:
            return Response({"detail": "Transfer not found."}, status=status.HTTP_404_NOT_FOUND)
        require_branch_permission(request.user, transfer.to_branch_id, "inventory.receive")
        if transfer.status not in (BranchTransfer.Status.DISPATCHED, BranchTransfer.Status.PARTIALLY_RECEIVED):
            return Response({"detail": "Transfer must be dispatched before receiving."}, status=status.HTTP_400_BAD_REQUEST)

        serializer = ReceiveBranchTransferSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            item_map = {str(i.id): i for i in transfer.items.all()}
            for entry in serializer.validated_data["items"]:
                t_item = item_map.get(str(entry["transfer_item_id"]))
                if not t_item:
                    return Response({"detail": "Transfer item not found."}, status=status.HTTP_404_NOT_FOUND)
                qty = entry["received_qty"]
                if qty <= Decimal("0") or t_item.received_qty + qty > t_item.dispatched_qty:
                    return Response(
                        {"detail": f"Invalid received quantity for {t_item.product.name}."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                adjust_branch_stock(
                    branch=transfer.to_branch,
                    product=t_item.product,
                    variant=t_item.variant,
                    quantity_delta=qty,
                    movement_type=StockMovement.MovementType.TRANSFER_IN,
                    performed_by=request.user,
                    reference=transfer.reference,
                    reason=f"Transfer from {transfer.from_branch.name}",
                )
                t_item.received_qty += qty
                t_item.save(update_fields=["received_qty"])

            all_received = all(i.received_qty >= i.dispatched_qty for i in transfer.items.all())
            transfer.status = (
                BranchTransfer.Status.COMPLETED if all_received else BranchTransfer.Status.PARTIALLY_RECEIVED
            )
            transfer.save(update_fields=["status", "updated_at"])

        transfer.refresh_from_db()
        return Response(BranchTransferSerializer(transfer).data)


# ---- Stock Counts & Reconciliation ----

class BranchStockCountsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=StockCountSerializer(many=True), tags=["Stock Counts"])
    def get(self, request, branch_id):
        branch, _, _ = require_branch_permission(request.user, branch_id, "inventory.view")
        counts = StockCount.objects.filter(branch=branch).prefetch_related("items__product")
        return Response(StockCountSerializer(counts, many=True).data)

    @extend_schema(request=CreateStockCountSerializer, responses=StockCountSerializer, tags=["Stock Counts"])
    def post(self, request, branch_id):
        branch, _, _ = require_branch_permission(request.user, branch_id, "inventory.adjust")
        serializer = CreateStockCountSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        with transaction.atomic():
            sc = StockCount.objects.create(
                company=branch.company,
                branch=branch,
                count_type=data["count_type"],
                notes=data.get("notes", ""),
                counted_by=request.user,
            )
            for entry in data["items"]:
                product = Product.objects.filter(id=entry["product_id"], company=branch.company).first()
                if not product:
                    return Response({"detail": "Product not found in company."}, status=status.HTTP_404_NOT_FOUND)
                variant = None
                if entry.get("variant_id"):
                    variant = ProductVariant.objects.filter(id=entry["variant_id"], product=product).first()

                inv = BranchInventory.objects.filter(branch=branch, product=product, variant=variant).first()
                expected = inv.quantity if inv else Decimal("0.000")
                counted = entry["counted_quantity"]
                diff = counted - expected
                diff_val = (diff * product.purchase_price).quantize(Decimal("0.01"))

                StockCountItem.objects.create(
                    stock_count=sc,
                    product=product,
                    variant=variant,
                    expected_quantity=expected,
                    counted_quantity=counted,
                    discrepancy_quantity=diff,
                    discrepancy_value=diff_val,
                )

        sc.refresh_from_db()
        return Response(StockCountSerializer(sc).data, status=status.HTTP_201_CREATED)


class ApproveStockCountView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=StockCountSerializer, tags=["Stock Counts"])
    def post(self, request, count_id):
        sc = StockCount.objects.prefetch_related("items__product", "items__variant").filter(id=count_id).first()
        if not sc:
            return Response({"detail": "Stock count not found."}, status=status.HTTP_404_NOT_FOUND)
        require_branch_permission(request.user, sc.branch_id, "inventory.adjust")
        if sc.status != StockCount.Status.PENDING_APPROVAL:
            return Response({"detail": "Stock count has already been processed."}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            for item in sc.items.all():
                if item.discrepancy_quantity != Decimal("0"):
                    adjust_branch_stock(
                        branch=sc.branch,
                        product=item.product,
                        variant=item.variant,
                        quantity_delta=item.discrepancy_quantity,
                        movement_type=StockMovement.MovementType.ADJUSTMENT,
                        performed_by=request.user,
                        reference=f"COUNT-{str(sc.id)[:8].upper()}",
                        reason="Approved physical stock count reconciliation",
                    )
            sc.status = StockCount.Status.APPROVED
            sc.approved_by = request.user
            sc.approved_at = timezone.now()
            sc.save(update_fields=["status", "approved_by", "approved_at"])

        return Response(StockCountSerializer(sc).data)


# ---- Damaged, Lost & Wasted Goods ----

class BranchInventoryLossesView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=InventoryLossSerializer(many=True), tags=["Inventory Losses"])
    def get(self, request, branch_id):
        branch, _, _ = require_branch_permission(request.user, branch_id, "inventory.view")
        losses = InventoryLoss.objects.filter(branch=branch).select_related("product")
        return Response(InventoryLossSerializer(losses, many=True).data)

    @extend_schema(request=CreateInventoryLossSerializer, responses=InventoryLossSerializer, tags=["Inventory Losses"])
    def post(self, request, branch_id):
        branch, _, _ = require_branch_permission(request.user, branch_id, "inventory.adjust")
        serializer = CreateInventoryLossSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        product = Product.objects.filter(id=data["product_id"], company=branch.company).first()
        if not product:
            return Response({"detail": "Product not found in company."}, status=status.HTTP_404_NOT_FOUND)

        variant = None
        if data.get("variant_id"):
            variant = ProductVariant.objects.filter(id=data["variant_id"], product=product).first()

        batch = None
        if data.get("batch_id"):
            batch = StockBatch.objects.filter(id=data["batch_id"], branch=branch, product=product).first()

        qty = data["quantity"]
        if qty <= Decimal("0"):
            return Response({"detail": "Loss quantity must be positive."}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            if batch:
                if batch.quantity < qty:
                    return Response({"detail": "Loss quantity exceeds batch quantity."}, status=status.HTTP_400_BAD_REQUEST)
                batch.quantity -= qty
                batch.save(update_fields=["quantity"])

            mv_type = (
                StockMovement.MovementType.EXPIRED
                if data["loss_type"] == InventoryLoss.LossType.EXPIRED
                else StockMovement.MovementType.DAMAGE
            )
            adjust_branch_stock(
                branch=branch,
                product=product,
                variant=variant,
                quantity_delta=-qty,
                movement_type=mv_type,
                performed_by=request.user,
                reason=data.get("reason", data["loss_type"]),
            )
            loss = InventoryLoss.objects.create(
                company=branch.company,
                branch=branch,
                product=product,
                variant=variant,
                batch=batch,
                loss_type=data["loss_type"],
                quantity=qty,
                estimated_value=(qty * product.purchase_price).quantize(Decimal("0.01")),
                reason=data.get("reason", ""),
                recorded_by=request.user,
            )
            log_audit(
                company=branch.company,
                branch=branch,
                user=request.user,
                action="inventory.loss_recorded",
                target_model="InventoryLoss",
                target_id=loss.id,
                metadata={"product": product.name, "loss_type": loss.loss_type, "quantity": str(qty)},
            )

        return Response(InventoryLossSerializer(loss).data, status=status.HTTP_201_CREATED)
