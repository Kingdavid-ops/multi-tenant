import uuid
from decimal import Decimal
from django.conf import settings
from django.db import models
from django.db.models import Q


class Sale(models.Model):
    class PaymentStatus(models.TextChoices):
        PAID = "paid", "Paid"
        PARTIALLY_PAID = "partially_paid", "Partially Paid"
        PENDING = "pending", "Pending"
        FAILED = "failed", "Failed"
        REFUNDED = "refunded", "Refunded"
        REVERSED = "reversed", "Reversed"

    class Status(models.TextChoices):
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.PROTECT,
        related_name="sales",
    )
    branch = models.ForeignKey(
        "branches.Branch",
        on_delete=models.PROTECT,
        related_name="sales",
    )
    cashier = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="processed_sales",
    )
    reference = models.CharField(max_length=64, unique=True)
    idempotency_key = models.CharField(max_length=128, null=True, blank=True)
    pos_device_id = models.CharField(max_length=100, blank=True, default="")
    customer = models.ForeignKey(
        "Customer",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sales",
    )
    customer_name = models.CharField(max_length=150, blank=True, default="")
    customer_phone = models.CharField(max_length=30, blank=True, default="")
    subtotal = models.DecimalField(max_digits=14, decimal_places=2)
    discount_total = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    tax_total = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    total_amount = models.DecimalField(max_digits=14, decimal_places=2)
    amount_paid = models.DecimalField(max_digits=14, decimal_places=2)
    change_given = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    payment_status = models.CharField(
        max_length=20,
        choices=PaymentStatus.choices,
        default=PaymentStatus.PAID,
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.COMPLETED,
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["branch", "idempotency_key"],
                condition=Q(idempotency_key__isnull=False),
                name="unique_sale_idempotency_per_branch",
            )
        ]

    def __str__(self):
        return f"{self.reference} ({self.total_amount})"


class SaleItem(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    sale = models.ForeignKey(
        Sale,
        on_delete=models.CASCADE,
        related_name="items",
    )
    product = models.ForeignKey(
        "catalog.Product",
        on_delete=models.PROTECT,
        related_name="sale_items",
    )
    variant = models.ForeignKey(
        "catalog.ProductVariant",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="sale_items",
    )
    product_name = models.CharField(max_length=255)
    quantity = models.DecimalField(max_digits=14, decimal_places=3)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    purchase_price_snapshot = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    discount_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    line_total = models.DecimalField(max_digits=14, decimal_places=2)

    def __str__(self):
        return f"{self.product_name} x {self.quantity}"


class Payment(models.Model):
    class Method(models.TextChoices):
        CASH = "cash", "Cash"
        BANK_TRANSFER = "bank_transfer", "Bank Transfer"
        CARD = "card", "Card"
        POS_TERMINAL = "pos_terminal", "POS Terminal"
        OTHER = "other", "Other"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    sale = models.ForeignKey(
        Sale,
        on_delete=models.CASCADE,
        related_name="payments",
    )
    method = models.CharField(max_length=20, choices=Method.choices)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    reference = models.CharField(max_length=120, blank=True, default="")
    is_gateway_verified = models.BooleanField(default=False)
    status = models.CharField(
        max_length=20,
        choices=Sale.PaymentStatus.choices,
        default=Sale.PaymentStatus.PAID,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.method}: {self.amount}"


class Receipt(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    sale = models.OneToOneField(
        Sale,
        on_delete=models.CASCADE,
        related_name="receipt",
    )
    receipt_number = models.CharField(max_length=64, unique=True)
    verification_token = models.CharField(max_length=64, unique=True)
    snapshot = models.JSONField(default=dict)
    reprint_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.receipt_number


class Customer(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey("companies.Company", on_delete=models.CASCADE, related_name="customers")
    name = models.CharField(max_length=150)
    phone_number = models.CharField(max_length=30, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    notes = models.TextField(blank=True, default="")
    total_spent = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]


class Printer(models.Model):
    class ConnectionType(models.TextChoices):
        BLUETOOTH = "bluetooth", "Bluetooth"
        USB = "usb", "USB"
        NETWORK = "network", "Network/Wi-Fi"
        DESKTOP = "desktop", "Desktop"

    class PaperWidth(models.TextChoices):
        MM_58 = "58mm", "58 mm"
        MM_80 = "80mm", "80 mm"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey("companies.Company", on_delete=models.CASCADE, related_name="printers")
    branch = models.ForeignKey("branches.Branch", on_delete=models.CASCADE, related_name="printers")
    name = models.CharField(max_length=120)
    connection_type = models.CharField(max_length=20, choices=ConnectionType.choices, default=ConnectionType.USB)
    paper_width = models.CharField(max_length=10, choices=PaperWidth.choices, default=PaperWidth.MM_80)
    address_or_identifier = models.CharField(max_length=255, blank=True, default="")
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)


class POSDevice(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey("companies.Company", on_delete=models.CASCADE, related_name="pos_devices")
    branch = models.ForeignKey("branches.Branch", on_delete=models.CASCADE, related_name="pos_devices")
    name = models.CharField(max_length=120)
    device_identifier = models.CharField(max_length=120)
    default_printer = models.ForeignKey(Printer, on_delete=models.SET_NULL, null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["company", "device_identifier"], name="unique_pos_device_per_company")
        ]


class CashierShift(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        CLOSED = "closed", "Closed"
        APPROVED = "approved", "Approved"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey("companies.Company", on_delete=models.PROTECT, related_name="cashier_shifts")
    branch = models.ForeignKey("branches.Branch", on_delete=models.PROTECT, related_name="cashier_shifts")
    cashier = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="cashier_shifts")
    pos_device = models.ForeignKey(POSDevice, on_delete=models.SET_NULL, null=True, blank=True)
    opened_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    opening_cash = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    expected_cash = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    actual_cash = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    discrepancy = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="approved_shifts"
    )

    class Meta:
        ordering = ["-opened_at"]


class ProductReturn(models.Model):
    class Condition(models.TextChoices):
        SELLABLE = "sellable", "Sellable"
        DAMAGED = "damaged", "Damaged"
        EXPIRED = "expired", "Expired"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey("companies.Company", on_delete=models.PROTECT, related_name="product_returns")
    branch = models.ForeignKey("branches.Branch", on_delete=models.PROTECT, related_name="product_returns")
    sale = models.ForeignKey(Sale, on_delete=models.PROTECT, related_name="returns")
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT, related_name="returns")
    variant = models.ForeignKey(
        "catalog.ProductVariant", on_delete=models.PROTECT, null=True, blank=True, related_name="returns"
    )
    quantity = models.DecimalField(max_digits=14, decimal_places=3)
    condition = models.CharField(max_length=20, choices=Condition.choices, default=Condition.SELLABLE)
    return_to_stock = models.BooleanField(default=True)
    reason = models.TextField(blank=True, default="")
    processed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="processed_returns"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class Refund(models.Model):
    class Status(models.TextChoices):
        PENDING_APPROVAL = "pending_approval", "Pending Approval"
        APPROVED = "approved", "Approved"
        COMPLETED = "completed", "Completed"
        REJECTED = "rejected", "Rejected"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey("companies.Company", on_delete=models.PROTECT, related_name="refunds")
    branch = models.ForeignKey("branches.Branch", on_delete=models.PROTECT, related_name="refunds")
    sale = models.ForeignKey(Sale, on_delete=models.PROTECT, related_name="refunds")
    product_return = models.OneToOneField(
        ProductReturn, on_delete=models.SET_NULL, null=True, blank=True, related_name="refund"
    )
    reference = models.CharField(max_length=64, unique=True)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    method = models.CharField(max_length=20, choices=Payment.Method.choices, default=Payment.Method.CASH)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.COMPLETED)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="requested_refunds"
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="approved_refunds"
    )
    created_at = models.DateTimeField(auto_now_add=True)


class Expense(models.Model):
    class Category(models.TextChoices):
        RENT = "rent", "Rent"
        ELECTRICITY = "electricity", "Electricity"
        TRANSPORT = "transport", "Transportation"
        STAFF = "staff", "Staff Expenses"
        MAINTENANCE = "maintenance", "Maintenance"
        OTHER = "other", "Other"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey("companies.Company", on_delete=models.PROTECT, related_name="expenses")
    branch = models.ForeignKey(
        "branches.Branch", on_delete=models.PROTECT, null=True, blank=True, related_name="expenses"
    )
    category = models.CharField(max_length=30, choices=Category.choices, default=Category.OTHER)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    description = models.TextField(blank=True, default="")
    incurred_at = models.DateField()
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="recorded_expenses"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-incurred_at", "-created_at"]
