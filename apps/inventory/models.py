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
