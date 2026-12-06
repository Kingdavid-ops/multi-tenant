from rest_framework import serializers
from apps.inventory.models import BranchInventory, StockMovement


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
