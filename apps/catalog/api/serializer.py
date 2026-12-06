from rest_framework import serializers
from apps.catalog.models import Product, ProductBarcode, ProductCategory, ProductVariant


class ProductCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductCategory
        fields = ["id", "company", "name", "parent", "created_at"]
        read_only_fields = ["id", "company", "created_at"]

    def validate_parent(self, value):
        company = self.context.get("company")
        if value and company and value.company_id != company.id:
            raise serializers.ValidationError("Parent category must belong to the same company.")
        return value


class ProductVariantSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductVariant
        fields = [
            "id",
            "name",
            "sku",
            "attributes",
            "purchase_price_override",
            "selling_price_override",
            "is_active",
        ]
        read_only_fields = ["id"]


class ProductBarcodeSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductBarcode
        fields = ["id", "barcode", "variant", "is_internal", "created_at"]
        read_only_fields = ["id", "created_at"]


class ProductSerializer(serializers.ModelSerializer):
    variants = ProductVariantSerializer(many=True, required=False)
    barcodes = ProductBarcodeSerializer(many=True, read_only=True)
    barcode = serializers.CharField(write_only=True, required=False, allow_blank=True)

    class Meta:
        model = Product
        fields = [
            "id",
            "company",
            "category",
            "name",
            "description",
            "image_url",
            "sku",
            "unit_of_measurement",
            "allow_fractional_quantity",
            "purchase_price",
            "selling_price",
            "min_stock_level",
            "track_expiration",
            "track_serial",
            "attributes",
            "is_active",
            "variants",
            "barcodes",
            "barcode",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "company", "created_at", "updated_at"]

    def validate_category(self, value):
        company = self.context.get("company")
        if value and company and value.company_id != company.id:
            raise serializers.ValidationError("Category must belong to the same company.")
        return value

    def validate_barcode(self, value):
        code = value.strip()
        company = self.context.get("company")
        if code and company and ProductBarcode.objects.filter(company=company, barcode=code).exists():
            raise serializers.ValidationError("A product with this barcode already exists in your company.")
        return code

    def validate_sku(self, value):
        sku = value.strip()
        company = self.context.get("company")
        if sku and company:
            qs = Product.objects.filter(company=company, sku=sku)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError("A product with this SKU already exists in your company.")
        return sku

    def create(self, validated_data):
        variants_data = validated_data.pop("variants", [])
        barcode_value = validated_data.pop("barcode", "").strip()
        product = Product.objects.create(**validated_data)

        for v_data in variants_data:
            ProductVariant.objects.create(product=product, **v_data)

        if barcode_value:
            ProductBarcode.objects.create(
                company=product.company,
                product=product,
                barcode=barcode_value,
                is_internal=False,
            )
        return product

    def update(self, instance, validated_data):
        validated_data.pop("variants", None)
        validated_data.pop("barcode", None)
        return super().update(instance, validated_data)


class BarcodeAssignSerializer(serializers.Serializer):
    barcode = serializers.CharField(max_length=128, required=False, allow_blank=True)
    variant_id = serializers.UUIDField(required=False, allow_null=True)
