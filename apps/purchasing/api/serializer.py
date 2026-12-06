from rest_framework import serializers
from apps.purchasing.models import (
    ProductPriceHistory,
    PurchaseOrder,
    PurchaseOrderItem,
    Supplier,
    SupplierPayment,
)


class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        fields = [
            "id",
            "company",
            "name",
            "contact_name",
            "phone_number",
            "email",
            "address",
            "notes",
            "is_active",
            "created_at",
        ]
        read_only_fields = ["id", "company", "created_at"]


class SupplierPaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = SupplierPayment
        fields = ["id", "supplier", "purchase_order", "amount", "method", "reference", "paid_at"]
        read_only_fields = ["id", "supplier", "paid_at"]


class PurchaseOrderItemInputSerializer(serializers.Serializer):
    product_id = serializers.UUIDField()
    variant_id = serializers.UUIDField(required=False, allow_null=True)
    ordered_qty = serializers.DecimalField(max_digits=14, decimal_places=3)
    unit_cost = serializers.DecimalField(max_digits=12, decimal_places=2)


class CreatePurchaseOrderSerializer(serializers.Serializer):
    supplier_id = serializers.UUIDField()
    expected_delivery_date = serializers.DateField(required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    items = PurchaseOrderItemInputSerializer(many=True, allow_empty=False)


class ReceivePOItemInputSerializer(serializers.Serializer):
    po_item_id = serializers.UUIDField()
    received_qty = serializers.DecimalField(max_digits=14, decimal_places=3)
    batch_number = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    expiration_date = serializers.DateField(required=False, allow_null=True)


class ReceivePurchaseOrderSerializer(serializers.Serializer):
    items = ReceivePOItemInputSerializer(many=True, allow_empty=False)


class PurchaseOrderItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)

    class Meta:
        model = PurchaseOrderItem
        fields = [
            "id",
            "product",
            "product_name",
            "variant",
            "ordered_qty",
            "received_qty",
            "unit_cost",
            "line_total",
        ]


class PurchaseOrderSerializer(serializers.ModelSerializer):
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    items = PurchaseOrderItemSerializer(many=True, read_only=True)

    class Meta:
        model = PurchaseOrder
        fields = [
            "id",
            "company",
            "branch",
            "supplier",
            "supplier_name",
            "reference",
            "status",
            "expected_delivery_date",
            "total_cost",
            "amount_paid",
            "notes",
            "items",
            "created_at",
            "updated_at",
        ]


class ProductPriceHistorySerializer(serializers.ModelSerializer):
    changed_by_email = serializers.EmailField(source="changed_by.email", read_only=True, default=None)

    class Meta:
        model = ProductPriceHistory
        fields = [
            "id",
            "product",
            "old_purchase_price",
            "new_purchase_price",
            "old_selling_price",
            "new_selling_price",
            "changed_by_email",
            "reason",
            "created_at",
        ]
