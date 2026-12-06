from rest_framework import serializers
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


class BranchInventorySerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    sku = serializers.CharField(source="product.sku", read_only=True)
    variant_name = serializers.CharField(source="variant.name", read_only=True, default=None)
    unit_of_measurement = serializers.CharField(source="product.unit_of_measurement", read_only=True)
    effective_selling_price = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    effective_min_stock = serializers.DecimalField(max_digits=12, decimal_places=3, read_only=True)
    is_low_stock = serializers.BooleanField(read_only=True)

    class Meta:
        model = BranchInventory
        fields = [
            "id",
            "branch",
            "product",
            "product_name",
            "sku",
            "variant",
            "variant_name",
            "unit_of_measurement",
            "quantity",
            "selling_price_override",
            "effective_selling_price",
            "min_stock_level_override",
            "effective_min_stock",
            "is_low_stock",
            "is_available",
            "updated_at",
        ]


class StockAdjustmentSerializer(serializers.Serializer):
    product_id = serializers.UUIDField()
    variant_id = serializers.UUIDField(required=False, allow_null=True)
    quantity_delta = serializers.DecimalField(max_digits=14, decimal_places=3)
    movement_type = serializers.ChoiceField(
        choices=[
            StockMovement.MovementType.PURCHASE,
            StockMovement.MovementType.ADJUSTMENT,
            StockMovement.MovementType.DAMAGE,
            StockMovement.MovementType.EXPIRED,
        ],
        default=StockMovement.MovementType.ADJUSTMENT,
    )
    reference = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")
    reason = serializers.CharField(required=False, allow_blank=True, default="")
    selling_price_override = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False, allow_null=True
    )
    min_stock_level_override = serializers.DecimalField(
        max_digits=12, decimal_places=3, required=False, allow_null=True
    )


class StockMovementSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    variant_name = serializers.CharField(source="variant.name", read_only=True, default=None)
    performed_by_email = serializers.EmailField(source="performed_by.email", read_only=True, default=None)

    class Meta:
        model = StockMovement
        fields = [
            "id",
            "branch",
            "product",
            "product_name",
            "variant",
            "variant_name",
            "movement_type",
            "previous_quantity",
            "quantity_delta",
            "new_quantity",
            "reference",
            "reason",
            "performed_by",
            "performed_by_email",
            "created_at",
        ]


class StockBatchSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    variant_name = serializers.CharField(source="variant.name", read_only=True, default=None)

    class Meta:
        model = StockBatch
        fields = [
            "id",
            "branch",
            "product",
            "product_name",
            "variant",
            "variant_name",
            "batch_number",
            "quantity",
            "expiration_date",
            "cost_price",
            "is_recalled",
            "received_at",
        ]
        read_only_fields = ["id", "branch", "received_at"]


class ReceiveStockBatchSerializer(serializers.Serializer):
    product_id = serializers.UUIDField()
    variant_id = serializers.UUIDField(required=False, allow_null=True)
    batch_number = serializers.CharField(max_length=100)
    quantity = serializers.DecimalField(max_digits=14, decimal_places=3)
    expiration_date = serializers.DateField(required=False, allow_null=True)
    cost_price = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)
    reference = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")


class ExpirationAlertSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="batch.product.name", read_only=True)
    batch_number = serializers.CharField(source="batch.batch_number", read_only=True)
    expiration_date = serializers.DateField(source="batch.expiration_date", read_only=True)
    available_quantity = serializers.DecimalField(
        source="batch.quantity", max_digits=14, decimal_places=3, read_only=True
    )
    branch_name = serializers.CharField(source="branch.name", read_only=True)

    class Meta:
        model = ExpirationAlert
        fields = [
            "id",
            "branch",
            "branch_name",
            "batch",
            "batch_number",
            "product_name",
            "expiration_date",
            "available_quantity",
            "status",
            "snoozed_until",
            "created_at",
        ]


class TransferItemInputSerializer(serializers.Serializer):
    product_id = serializers.UUIDField()
    variant_id = serializers.UUIDField(required=False, allow_null=True)
    batch_id = serializers.UUIDField(required=False, allow_null=True)
    requested_qty = serializers.DecimalField(max_digits=14, decimal_places=3)


class CreateBranchTransferSerializer(serializers.Serializer):
    from_branch_id = serializers.UUIDField()
    to_branch_id = serializers.UUIDField()
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    items = TransferItemInputSerializer(many=True, allow_empty=False)


class ReceiveTransferItemSerializer(serializers.Serializer):
    transfer_item_id = serializers.UUIDField()
    received_qty = serializers.DecimalField(max_digits=14, decimal_places=3)


class ReceiveBranchTransferSerializer(serializers.Serializer):
    items = ReceiveTransferItemSerializer(many=True, allow_empty=False)


class TransferItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)

    class Meta:
        model = TransferItem
        fields = [
            "id",
            "product",
            "product_name",
            "variant",
            "batch",
            "requested_qty",
            "dispatched_qty",
            "received_qty",
        ]


class BranchTransferSerializer(serializers.ModelSerializer):
    from_branch_name = serializers.CharField(source="from_branch.name", read_only=True)
    to_branch_name = serializers.CharField(source="to_branch.name", read_only=True)
    items = TransferItemSerializer(many=True, read_only=True)

    class Meta:
        model = BranchTransfer
        fields = [
            "id",
            "company",
            "from_branch",
            "from_branch_name",
            "to_branch",
            "to_branch_name",
            "reference",
            "status",
            "notes",
            "requested_by",
            "approved_by",
            "items",
            "created_at",
            "updated_at",
        ]


class StockCountItemInputSerializer(serializers.Serializer):
    product_id = serializers.UUIDField()
    variant_id = serializers.UUIDField(required=False, allow_null=True)
    counted_quantity = serializers.DecimalField(max_digits=14, decimal_places=3)


class CreateStockCountSerializer(serializers.Serializer):
    count_type = serializers.ChoiceField(choices=StockCount.CountType.choices, default=StockCount.CountType.CYCLE)
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    items = StockCountItemInputSerializer(many=True, allow_empty=False)


class StockCountItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)

    class Meta:
        model = StockCountItem
        fields = [
            "id",
            "product",
            "product_name",
            "variant",
            "expected_quantity",
            "counted_quantity",
            "discrepancy_quantity",
            "discrepancy_value",
        ]


class StockCountSerializer(serializers.ModelSerializer):
    items = StockCountItemSerializer(many=True, read_only=True)

    class Meta:
        model = StockCount
        fields = [
            "id",
            "branch",
            "count_type",
            "status",
            "notes",
            "counted_by",
            "approved_by",
            "items",
            "created_at",
            "approved_at",
        ]


class CreateInventoryLossSerializer(serializers.Serializer):
    product_id = serializers.UUIDField()
    variant_id = serializers.UUIDField(required=False, allow_null=True)
    batch_id = serializers.UUIDField(required=False, allow_null=True)
    loss_type = serializers.ChoiceField(choices=InventoryLoss.LossType.choices)
    quantity = serializers.DecimalField(max_digits=14, decimal_places=3)
    reason = serializers.CharField(required=False, allow_blank=True, default="")


class InventoryLossSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)

    class Meta:
        model = InventoryLoss
        fields = [
            "id",
            "branch",
            "product",
            "product_name",
            "variant",
            "batch",
            "loss_type",
            "quantity",
            "estimated_value",
            "reason",
            "recorded_by",
            "created_at",
        ]
