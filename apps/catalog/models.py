import uuid
from decimal import Decimal
from django.db import models
from django.db.models import Q


class ProductCategory(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="product_categories",
    )
    name = models.CharField(max_length=120)
    parent = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="subcategories",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "name"],
                name="unique_category_per_company",
            )
        ]

    def __str__(self):
        return f"{self.company.name} - {self.name}"


class Product(models.Model):
    class UnitOfMeasurement(models.TextChoices):
        PIECES = "pcs", "Pieces"
        CARTONS = "cartons", "Cartons"
        PACKS = "packs", "Packs"
        KILOGRAMS = "kg", "Kilograms"
        GRAMS = "g", "Grams"
        LITRES = "l", "Litres"
        MILLILITRES = "ml", "Millilitres"
        METRES = "m", "Metres"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.PROTECT,
        related_name="products",
    )
    category = models.ForeignKey(
        ProductCategory,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="products",
    )
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    image_url = models.URLField(blank=True, default="")
    sku = models.CharField(max_length=100, blank=True, default="")
    unit_of_measurement = models.CharField(
        max_length=20,
        choices=UnitOfMeasurement.choices,
        default=UnitOfMeasurement.PIECES,
    )
    allow_fractional_quantity = models.BooleanField(default=False)
    purchase_price = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    selling_price = models.DecimalField(max_digits=12, decimal_places=2)
    min_stock_level = models.DecimalField(max_digits=12, decimal_places=3, default=Decimal("0.000"))
    track_expiration = models.BooleanField(default=False)
    track_serial = models.BooleanField(default=False)
    attributes = models.JSONField(default=dict, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "sku"],
                condition=~Q(sku=""),
                name="unique_nonempty_sku_per_company",
            )
        ]

    def __str__(self):
        return f"{self.company.name} - {self.name}"


class ProductVariant(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="variants",
    )
    name = models.CharField(max_length=150)
    sku = models.CharField(max_length=100, blank=True, default="")
    attributes = models.JSONField(default=dict, blank=True)
    purchase_price_override = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    selling_price_override = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.product.name} ({self.name})"


class ProductBarcode(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="product_barcodes",
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="barcodes",
    )
    variant = models.ForeignKey(
        ProductVariant,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="barcodes",
    )
    barcode = models.CharField(max_length=128)
    is_internal = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["company", "barcode"],
                name="unique_company_barcode",
            )
        ]

    def __str__(self):
        return f"{self.barcode} -> {self.product.name}"
