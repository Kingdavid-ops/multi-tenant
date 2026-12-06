from decimal import Decimal
from rest_framework import serializers
from apps.sales.models import (
    CashierShift,
    Customer,
    Expense,
    POSDevice,
    Payment,
    Printer,
    ProductReturn,
    Receipt,
    Refund,
    Sale,
    SaleItem,
)


class CheckoutItemInputSerializer(serializers.Serializer):
    product_id = serializers.UUIDField()
    variant_id = serializers.UUIDField(required=False, allow_null=True)
    quantity = serializers.DecimalField(max_digits=14, decimal_places=3, min_value=Decimal("0.001"))
    discount_amount = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False, default=Decimal("0.00"), min_value=Decimal("0.00")
    )


class CheckoutPaymentInputSerializer(serializers.Serializer):
    method = serializers.ChoiceField(choices=Payment.Method.choices)
    amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.01"))
    reference = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")


class POSCheckoutSerializer(serializers.Serializer):
    items = CheckoutItemInputSerializer(many=True, allow_empty=False)
    payments = CheckoutPaymentInputSerializer(many=True, allow_empty=False)
    discount_total = serializers.DecimalField(
        max_digits=14, decimal_places=2, required=False, default=Decimal("0.00"), min_value=Decimal("0.00")
    )
    tax_total = serializers.DecimalField(
        max_digits=14, decimal_places=2, required=False, default=Decimal("0.00"), min_value=Decimal("0.00")
    )
    customer_id = serializers.UUIDField(required=False, allow_null=True)
    customer_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
    customer_phone = serializers.CharField(
        max_length=30, required=False, allow_blank=True, default=""
    )
    pos_device_id = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    idempotency_key = serializers.CharField(max_length=128, required=False, allow_blank=True, default="")


class SaleItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = SaleItem
        fields = [
            "id",
            "product",
            "variant",
            "product_name",
            "quantity",
            "unit_price",
            "discount_amount",
            "line_total",
        ]


class PaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payment
        fields = ["id", "method", "amount", "reference", "is_gateway_verified", "status", "created_at"]


class ReceiptSerializer(serializers.ModelSerializer):
    class Meta:
        model = Receipt
        fields = ["id", "receipt_number", "verification_token", "snapshot", "reprint_count", "created_at"]


class SaleSerializer(serializers.ModelSerializer):
    items = SaleItemSerializer(many=True, read_only=True)
    payments = PaymentSerializer(many=True, read_only=True)
    receipt = ReceiptSerializer(read_only=True)
    cashier_email = serializers.EmailField(source="cashier.email", read_only=True)

    class Meta:
        model = Sale
        fields = [
            "id",
            "company",
            "branch",
            "cashier",
            "cashier_email",
            "reference",
            "pos_device_id",
            "customer_name",
            "customer_phone",
            "subtotal",
            "discount_total",
            "tax_total",
            "total_amount",
            "amount_paid",
            "change_given",
            "payment_status",
            "status",
            "items",
            "payments",
            "receipt",
            "created_at",
        ]


class CustomerSerializer(serializers.ModelSerializer):
    class Meta:
        model = Customer
        fields = ["id", "company", "name", "phone_number", "email", "notes", "total_spent", "created_at"]
        read_only_fields = ["id", "company", "total_spent", "created_at"]


class PrinterSerializer(serializers.ModelSerializer):
    class Meta:
        model = Printer
        fields = [
            "id",
            "company",
            "branch",
            "name",
            "connection_type",
            "paper_width",
            "address_or_identifier",
            "is_default",
            "created_at",
        ]
        read_only_fields = ["id", "company", "branch", "created_at"]


class POSDeviceSerializer(serializers.ModelSerializer):
    class Meta:
        model = POSDevice
        fields = [
            "id",
            "company",
            "branch",
            "name",
            "device_identifier",
            "default_printer",
            "is_active",
            "created_at",
        ]
        read_only_fields = ["id", "company", "branch", "created_at"]


class CashierShiftSerializer(serializers.ModelSerializer):
    cashier_email = serializers.EmailField(source="cashier.email", read_only=True)

    class Meta:
        model = CashierShift
        fields = [
            "id",
            "branch",
            "cashier",
            "cashier_email",
            "pos_device",
            "opened_at",
            "closed_at",
            "opening_cash",
            "expected_cash",
            "actual_cash",
            "discrepancy",
            "status",
            "approved_by",
        ]
        read_only_fields = [
            "id",
            "branch",
            "cashier",
            "opened_at",
            "closed_at",
            "expected_cash",
            "discrepancy",
            "status",
            "approved_by",
        ]


class OpenShiftSerializer(serializers.Serializer):
    opening_cash = serializers.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    pos_device_id = serializers.UUIDField(required=False, allow_null=True)


class CloseShiftSerializer(serializers.Serializer):
    actual_cash = serializers.DecimalField(max_digits=14, decimal_places=2)


class CreateReturnSerializer(serializers.Serializer):
    sale_id = serializers.UUIDField()
    product_id = serializers.UUIDField()
    variant_id = serializers.UUIDField(required=False, allow_null=True)
    quantity = serializers.DecimalField(max_digits=14, decimal_places=3, min_value=Decimal("0.001"))
    condition = serializers.ChoiceField(
        choices=ProductReturn.Condition.choices, default=ProductReturn.Condition.SELLABLE
    )
    return_to_stock = serializers.BooleanField(default=True)
    refund_amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.00"))
    refund_method = serializers.ChoiceField(choices=Payment.Method.choices, default=Payment.Method.CASH)
    reason = serializers.CharField(required=False, allow_blank=True, default="")


class RefundSerializer(serializers.ModelSerializer):
    class Meta:
        model = Refund
        fields = ["id", "reference", "amount", "method", "status", "created_at"]


class ProductReturnSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    refund = RefundSerializer(read_only=True)

    class Meta:
        model = ProductReturn
        fields = [
            "id",
            "branch",
            "sale",
            "product",
            "product_name",
            "variant",
            "quantity",
            "condition",
            "return_to_stock",
            "reason",
            "refund",
            "created_at",
        ]


class ExpenseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Expense
        fields = [
            "id",
            "company",
            "branch",
            "category",
            "amount",
            "description",
            "incurred_at",
            "recorded_by",
            "created_at",
        ]
        read_only_fields = ["id", "company", "branch", "recorded_by", "created_at"]
