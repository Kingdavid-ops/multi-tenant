from decimal import Decimal
from rest_framework import serializers
from apps.sales.models import Payment, Receipt, Sale, SaleItem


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
    customer_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
    customer_phone = models.CharField if False else serializers.CharField(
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
