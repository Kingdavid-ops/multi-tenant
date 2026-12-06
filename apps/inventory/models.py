import uuid
from decimal import Decimal
from django.conf import settings
from django.db import models
from django.db.models import Q


class BranchInventory(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey(
        "branches.Branch",
        on_delete=models.PROTECT,
        related_name="inventory_items",
    )
    product = models.ForeignKey(
        "catalog.Product",
        on_delete=models.PROTECT,
        related_name="branch_inventories",
    )
    variant = models.ForeignKey(
        "catalog.ProductVariant",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="branch_inventories",
    )
    quantity = models.DecimalField(max_digits=14, decimal_places=3, default=Decimal("0.000"))
    selling_price_override = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    min_stock_level_override = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    is_available = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["product__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["branch", "product"],
                condition=Q(variant__isnull=True),
                name="unique_branch_product_no_variant",
            ),
            models.UniqueConstraint(
                fields=["branch", "product", "variant"],
                condition=Q(variant__isnull=False),
                name="unique_branch_product_variant",
            ),
        ]

    @property
    def effective_min_stock(self) -> Decimal:
        if self.min_stock_level_override is not None:
            return self.min_stock_level_override
        return self.product.min_stock_level

    @property
    def effective_selling_price(self) -> Decimal:
        if self.selling_price_override is not None:
            return self.selling_price_override
        if self.variant and self.variant.selling_price_override is not None:
            return self.variant.selling_price_override
        return self.product.selling_price

    @property
    def is_low_stock(self) -> bool:
        return self.quantity <= self.effective_min_stock

    def __str__(self):
        return f"{self.branch.name} | {self.product.name}: {self.quantity}"


class StockMovement(models.Model):
    class MovementType(models.TextChoices):
        PURCHASE = "purchase", "Purchase Received"
        SALE = "sale", "Sale"
        RETURN = "return", "Customer Return"
        TRANSFER_IN = "transfer_in", "Transfer In"
        TRANSFER_OUT = "transfer_out", "Transfer Out"
        ADJUSTMENT = "adjustment", "Manual Adjustment"
        DAMAGE = "damage", "Damaged / Loss"
        EXPIRED = "expired", "Expired"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.PROTECT,
        related_name="stock_movements",
    )
    branch = models.ForeignKey(
        "branches.Branch",
        on_delete=models.PROTECT,
        related_name="stock_movements",
    )
    product = models.ForeignKey(
        "catalog.Product",
        on_delete=models.PROTECT,
        related_name="stock_movements",
    )
    variant = models.ForeignKey(
        "catalog.ProductVariant",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="stock_movements",
    )
    movement_type = models.CharField(max_length=20, choices=MovementType.choices)
    previous_quantity = models.DecimalField(max_digits=14, decimal_places=3)
    quantity_delta = models.DecimalField(max_digits=14, decimal_places=3)
    new_quantity = models.DecimalField(max_digits=14, decimal_places=3)
    reference = models.CharField(max_length=120, blank=True, default="")
    reason = models.TextField(blank=True, default="")
    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="stock_movements",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.branch.name} | {self.product.name} ({self.quantity_delta:+})"


class StockBatch(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey(
        "branches.Branch",
        on_delete=models.PROTECT,
        related_name="stock_batches",
    )
    product = models.ForeignKey(
        "catalog.Product",
        on_delete=models.PROTECT,
        related_name="stock_batches",
    )
    variant = models.ForeignKey(
        "catalog.ProductVariant",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="stock_batches",
    )
    batch_number = models.CharField(max_length=100)
    quantity = models.DecimalField(max_digits=14, decimal_places=3, default=Decimal("0.000"))
    expiration_date = models.DateField(null=True, blank=True, db_index=True)
    cost_price = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    is_recalled = models.BooleanField(default=False)
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["expiration_date", "received_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["branch", "product", "batch_number"],
                condition=Q(variant__isnull=True),
                name="unique_batch_no_variant",
            ),
            models.UniqueConstraint(
                fields=["branch", "product", "variant", "batch_number"],
                condition=Q(variant__isnull=False),
                name="unique_batch_with_variant",
            ),
        ]

    def __str__(self):
        return f"{self.branch.name} | {self.product.name} | Batch {self.batch_number}"


class ExpirationAlert(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        SNOOZED = "snoozed", "Snoozed"
        REVIEWED = "reviewed", "Reviewed"
        RESOLVED = "resolved", "Resolved"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="expiration_alerts",
    )
    branch = models.ForeignKey(
        "branches.Branch",
        on_delete=models.CASCADE,
        related_name="expiration_alerts",
    )
    batch = models.ForeignKey(
        StockBatch,
        on_delete=models.CASCADE,
        related_name="alerts",
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
    snoozed_until = models.DateTimeField(null=True, blank=True)
    acknowledged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="acknowledged_expiration_alerts",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["batch__expiration_date", "-created_at"]


class BranchTransfer(models.Model):
    class Status(models.TextChoices):
        REQUESTED = "requested", "Requested"
        APPROVED = "approved", "Approved"
        DISPATCHED = "dispatched", "Dispatched"
        PARTIALLY_RECEIVED = "partially_received", "Partially Received"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.PROTECT,
        related_name="branch_transfers",
    )
    from_branch = models.ForeignKey(
        "branches.Branch",
        on_delete=models.PROTECT,
        related_name="outgoing_transfers",
    )
    to_branch = models.ForeignKey(
        "branches.Branch",
        on_delete=models.PROTECT,
        related_name="incoming_transfers",
    )
    reference = models.CharField(max_length=64, unique=True)
    status = models.CharField(max_length=25, choices=Status.choices, default=Status.REQUESTED)
    notes = models.TextField(blank=True, default="")
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="requested_transfers",
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_transfers",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]


class TransferItem(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    transfer = models.ForeignKey(
        BranchTransfer,
        on_delete=models.CASCADE,
        related_name="items",
    )
    product = models.ForeignKey(
        "catalog.Product",
        on_delete=models.PROTECT,
        related_name="transfer_items",
    )
    variant = models.ForeignKey(
        "catalog.ProductVariant",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="transfer_items",
    )
    batch = models.ForeignKey(
        StockBatch,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="transfer_items",
    )
    requested_qty = models.DecimalField(max_digits=14, decimal_places=3)
    dispatched_qty = models.DecimalField(max_digits=14, decimal_places=3, default=Decimal("0.000"))
    received_qty = models.DecimalField(max_digits=14, decimal_places=3, default=Decimal("0.000"))


class StockCount(models.Model):
    class CountType(models.TextChoices):
        FULL = "full", "Full Count"
        CYCLE = "cycle", "Cycle Count"

    class Status(models.TextChoices):
        PENDING_APPROVAL = "pending_approval", "Pending Approval"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.PROTECT,
        related_name="stock_counts",
    )
    branch = models.ForeignKey(
        "branches.Branch",
        on_delete=models.PROTECT,
        related_name="stock_counts",
    )
    count_type = models.CharField(max_length=20, choices=CountType.choices, default=CountType.CYCLE)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING_APPROVAL)
    notes = models.TextField(blank=True, default="")
    counted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="stock_counts",
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_stock_counts",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class StockCountItem(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    stock_count = models.ForeignKey(
        StockCount,
        on_delete=models.CASCADE,
        related_name="items",
    )
    product = models.ForeignKey(
        "catalog.Product",
        on_delete=models.PROTECT,
        related_name="stock_count_items",
    )
    variant = models.ForeignKey(
        "catalog.ProductVariant",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="stock_count_items",
    )
    expected_quantity = models.DecimalField(max_digits=14, decimal_places=3)
    counted_quantity = models.DecimalField(max_digits=14, decimal_places=3)
    discrepancy_quantity = models.DecimalField(max_digits=14, decimal_places=3)
    discrepancy_value = models.DecimalField(max_digits=14, decimal_places=2)


class InventoryLoss(models.Model):
    class LossType(models.TextChoices):
        DAMAGED = "damaged", "Damaged"
        MISSING = "missing", "Missing"
        EXPIRED = "expired", "Expired"
        DEFECTIVE_RETURN = "defective_return", "Returned Defective"
        INTERNAL_CONSUMPTION = "internal_consumption", "Internal Consumption"
        OTHER = "other", "Other"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.PROTECT,
        related_name="inventory_losses",
    )
    branch = models.ForeignKey(
        "branches.Branch",
        on_delete=models.PROTECT,
        related_name="inventory_losses",
    )
    product = models.ForeignKey(
        "catalog.Product",
        on_delete=models.PROTECT,
        related_name="inventory_losses",
    )
    variant = models.ForeignKey(
        "catalog.ProductVariant",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="inventory_losses",
    )
    batch = models.ForeignKey(
        StockBatch,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="inventory_losses",
    )
    loss_type = models.CharField(max_length=25, choices=LossType.choices)
    quantity = models.DecimalField(max_digits=14, decimal_places=3)
    estimated_value = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    reason = models.TextField(blank=True, default="")
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="recorded_inventory_losses",
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_inventory_losses",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
