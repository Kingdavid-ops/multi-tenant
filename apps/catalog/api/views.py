import csv
import io
import uuid
from decimal import Decimal, InvalidOperation
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import log_audit
from apps.purchasing.models import ProductPriceHistory
from apps.catalog.api.serializer import (
    BarcodeAssignSerializer,
    ProductBarcodeSerializer,
    ProductCategorySerializer,
    ProductSerializer,
)
from apps.catalog.models import Product, ProductBarcode, ProductCategory, ProductVariant
from apps.inventory.models import BranchInventory
from apps.permissions.services import (
    get_branch_and_access,
    has_branch_permission,
    has_company_permission,
    require_company_permission,
)


class CategoryListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=ProductCategorySerializer(many=True), tags=["Catalog"])
    def get(self, request, company_id):
        company, _ = require_company_permission(request.user, company_id, "product.view")
        categories = ProductCategory.objects.filter(company=company).order_by("name")
        return Response(ProductCategorySerializer(categories, many=True).data)

    @extend_schema(request=ProductCategorySerializer, responses=ProductCategorySerializer, tags=["Catalog"])
    def post(self, request, company_id):
        company, _ = require_company_permission(request.user, company_id, "product.create")
        serializer = ProductCategorySerializer(data=request.data, context={"company": company})
        serializer.is_valid(raise_exception=True)
        category = serializer.save(company=company)
        return Response(ProductCategorySerializer(category).data, status=status.HTTP_201_CREATED)


class CategoryDetailView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=ProductCategorySerializer, responses=ProductCategorySerializer, tags=["Catalog"])
    def patch(self, request, company_id, category_id):
        company, _ = require_company_permission(request.user, company_id, "product.edit")
        category = ProductCategory.objects.filter(id=category_id, company=company).first()
        if not category:
            return Response({"detail": "Category not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = ProductCategorySerializer(
            category, data=request.data, partial=True, context={"company": company}
        )
        serializer.is_valid(raise_exception=True)
        category = serializer.save()
        return Response(ProductCategorySerializer(category).data)

    @extend_schema(tags=["Catalog"])
    def delete(self, request, company_id, category_id):
        company, _ = require_company_permission(request.user, company_id, "product.delete")
        category = ProductCategory.objects.filter(id=category_id, company=company).first()
        if not category:
            return Response({"detail": "Category not found."}, status=status.HTTP_404_NOT_FOUND)
        category.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ProductListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=ProductSerializer(many=True), tags=["Catalog"])
    def get(self, request, company_id):
        company, _ = require_company_permission(request.user, company_id, "product.view")
        qs = Product.objects.filter(company=company).prefetch_related("variants", "barcodes")

        search = request.query_params.get("search", "").strip()
        if search:
            qs = qs.filter(
                Q(name__icontains=search)
                | Q(sku__icontains=search)
                | Q(barcodes__barcode__icontains=search)
            ).distinct()

        category_id = request.query_params.get("category")
        if category_id:
            qs = qs.filter(category_id=category_id)

        is_active = request.query_params.get("is_active")
        if is_active is not None:
            qs = qs.filter(is_active=is_active.lower() == "true")

        return Response(ProductSerializer(qs.order_by("name"), many=True).data)

    @extend_schema(request=ProductSerializer, responses=ProductSerializer, tags=["Catalog"])
    def post(self, request, company_id):
        company, _ = require_company_permission(request.user, company_id, "product.create")
        serializer = ProductSerializer(data=request.data, context={"company": company})
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            product = serializer.save(company=company)
            log_audit(
                company=company,
                user=request.user,
                action="product.created",
                target_model="Product",
                target_id=product.id,
                metadata={"name": product.name, "selling_price": str(product.selling_price)},
            )
        return Response(ProductSerializer(product).data, status=status.HTTP_201_CREATED)


class ProductDetailView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=ProductSerializer, tags=["Catalog"])
    def get(self, request, company_id, product_id):
        company, _ = require_company_permission(request.user, company_id, "product.view")
        product = (
            Product.objects.filter(id=product_id, company=company)
            .prefetch_related("variants", "barcodes")
            .first()
        )
        if not product:
            return Response({"detail": "Product not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(ProductSerializer(product).data)

    @extend_schema(request=ProductSerializer, responses=ProductSerializer, tags=["Catalog"])
    def patch(self, request, company_id, product_id):
        company, membership = require_company_permission(request.user, company_id, "product.edit")
        product = (
            Product.objects.filter(id=product_id, company=company)
            .prefetch_related("variants", "barcodes")
            .first()
        )
        if not product:
            return Response({"detail": "Product not found."}, status=status.HTTP_404_NOT_FOUND)

        price_fields = {"purchase_price", "selling_price"}
        if price_fields.intersection(request.data.keys()) and not has_company_permission(
            membership, "product.edit_price"
        ):
            return Response(
                {"detail": "Missing required permission: product.edit_price"},
                status=status.HTTP_403_FORBIDDEN,
            )

        old_purchase = product.purchase_price
        old_selling = product.selling_price

        serializer = ProductSerializer(
            product, data=request.data, partial=True, context={"company": company}
        )
        serializer.is_valid(raise_exception=True)
        product = serializer.save()

        if product.purchase_price != old_purchase or product.selling_price != old_selling:
            ProductPriceHistory.objects.create(
                company=company,
                product=product,
                old_purchase_price=old_purchase,
                new_purchase_price=product.purchase_price,
                old_selling_price=old_selling,
                new_selling_price=product.selling_price,
                changed_by=request.user,
                reason=request.data.get("price_change_reason", ""),
            )
            log_audit(
                company=company,
                user=request.user,
                action="product.price_changed",
                target_model="Product",
                target_id=product.id,
                metadata={
                    "old_purchase_price": str(old_purchase),
                    "new_purchase_price": str(product.purchase_price),
                    "old_selling_price": str(old_selling),
                    "new_selling_price": str(product.selling_price),
                },
            )
        else:
            log_audit(
                company=company,
                user=request.user,
                action="product.updated",
                target_model="Product",
                target_id=product.id,
                metadata={"name": product.name},
            )

        return Response(ProductSerializer(product).data)

    @extend_schema(tags=["Catalog"])
    def delete(self, request, company_id, product_id):
        company, _ = require_company_permission(request.user, company_id, "product.delete")
        product = Product.objects.filter(id=product_id, company=company).first()
        if not product:
            return Response({"detail": "Product not found."}, status=status.HTTP_404_NOT_FOUND)
        product.is_active = False
        product.save(update_fields=["is_active"])
        log_audit(
            company=company,
            user=request.user,
            action="product.deactivated",
            target_model="Product",
            target_id=product.id,
            metadata={"name": product.name},
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class GenerateOrAssignBarcodeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=BarcodeAssignSerializer, responses=ProductBarcodeSerializer, tags=["Catalog"])
    def post(self, request, company_id, product_id):
        company, _ = require_company_permission(request.user, company_id, "barcode.generate")
        product = Product.objects.filter(id=product_id, company=company).first()
        if not product:
            return Response({"detail": "Product not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = BarcodeAssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        variant = None
        variant_id = serializer.validated_data.get("variant_id")
        if variant_id:
            variant = ProductVariant.objects.filter(id=variant_id, product=product).first()
            if not variant:
                return Response({"detail": "Variant not found for this product."}, status=status.HTTP_404_NOT_FOUND)

        custom_code = serializer.validated_data.get("barcode", "").strip()
        is_internal = not bool(custom_code)
        code = custom_code or f"INT-{uuid.uuid4().hex[:10].upper()}"

        if ProductBarcode.objects.filter(company=company, barcode=code).exists():
            return Response(
                {"detail": "Barcode already exists in this company."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        barcode_obj = ProductBarcode.objects.create(
            company=company,
            product=product,
            variant=variant,
            barcode=code,
            is_internal=is_internal,
        )
        return Response(ProductBarcodeSerializer(barcode_obj).data, status=status.HTTP_201_CREATED)


class BranchBarcodeLookupView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=dict, tags=["Catalog"])
    def get(self, request, branch_id):
        branch, company_membership, branch_membership = get_branch_and_access(request.user, branch_id)
        if not (
            has_branch_permission(company_membership, branch_membership, "pos.sell")
            or has_branch_permission(company_membership, branch_membership, "product.view")
        ):
            return Response(
                {"detail": "Missing permission to look up barcodes."},
                status=status.HTTP_403_FORBIDDEN,
            )

        code = request.query_params.get("code", "").strip()
        if not code:
            return Response({"detail": "Query parameter 'code' is required."}, status=status.HTTP_400_BAD_REQUEST)

        barcode_obj = (
            ProductBarcode.objects.select_related("product", "variant", "product__category")
            .filter(company=branch.company, barcode=code, product__is_active=True)
            .first()
        )
        if not barcode_obj:
            return Response(
                {"detail": "Product not found for this barcode.", "barcode": code},
                status=status.HTTP_404_NOT_FOUND,
            )

        product = barcode_obj.product
        variant = barcode_obj.variant
        inv = BranchInventory.objects.filter(
            branch=branch, product=product, variant=variant
        ).first()

        effective_price = product.selling_price
        if variant and variant.selling_price_override is not None:
            effective_price = variant.selling_price_override
        if inv and inv.selling_price_override is not None:
            effective_price = inv.selling_price_override

        available_qty = inv.quantity if inv else 0
        is_available = (inv.is_available if inv else True) and available_qty > 0

        return Response(
            {
                "barcode": barcode_obj.barcode,
                "is_internal": barcode_obj.is_internal,
                "branch_id": str(branch.id),
                "product_id": str(product.id),
                "product_name": product.name,
                "sku": variant.sku if variant and variant.sku else product.sku,
                "variant_id": str(variant.id) if variant else None,
                "variant_name": variant.name if variant else None,
                "category": product.category.name if product.category else None,
                "unit_of_measurement": product.unit_of_measurement,
                "allow_fractional_quantity": product.allow_fractional_quantity,
                "selling_price": str(effective_price),
                "available_quantity": str(available_qty),
                "in_stock": is_available,
            }
        )


class ExportProductsCSVView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=["Catalog"])
    def get(self, request, company_id):
        company, _ = require_company_permission(request.user, company_id, "product.view")
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = f'attachment; filename="{company.name}_products.csv"'
        writer = csv.writer(response)
        writer.writerow(
            ["name", "sku", "barcode", "unit_of_measurement", "purchase_price", "selling_price", "min_stock_level"]
        )
        products = Product.objects.filter(company=company).prefetch_related("barcodes").order_by("name")
        for p in products:
            first_bc = p.barcodes.first()
            writer.writerow(
                [
                    p.name,
                    p.sku,
                    first_bc.barcode if first_bc else "",
                    p.unit_of_measurement,
                    str(p.purchase_price),
                    str(p.selling_price),
                    str(p.min_stock_level),
                ]
            )
        return response


class ImportProductsCSVView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=dict, tags=["Catalog"])
    def post(self, request, company_id):
        company, _ = require_company_permission(request.user, company_id, "product.create")
        preview = str(request.query_params.get("preview", request.data.get("preview", "true"))).lower() == "true"

        uploaded_file = request.FILES.get("file")
        if uploaded_file:
            csv_text = uploaded_file.read().decode("utf-8-sig")
        else:
            csv_text = request.data.get("csv_content", "")

        if not csv_text.strip():
            return Response({"detail": "Provide a CSV 'file' or 'csv_content'."}, status=status.HTTP_400_BAD_REQUEST)

        reader = csv.DictReader(io.StringIO(csv_text))
        existing_barcodes = set(
            ProductBarcode.objects.filter(company=company).values_list("barcode", flat=True)
        )
        seen_barcodes = set()
        valid_rows = []
        errors = []

        for idx, row in enumerate(reader, start=2):
            name = (row.get("name") or "").strip()
            if not name:
                errors.append({"row": idx, "error": "Missing product name."})
                continue
            try:
                selling_price = Decimal((row.get("selling_price") or "0").strip())
                purchase_price = Decimal((row.get("purchase_price") or "0").strip())
                min_stock = Decimal((row.get("min_stock_level") or "0").strip())
            except InvalidOperation:
                errors.append({"row": idx, "error": "Invalid numeric price or stock level."})
                continue

            barcode = (row.get("barcode") or "").strip()
            if barcode:
                if barcode in seen_barcodes or barcode in existing_barcodes:
                    errors.append({"row": idx, "error": f"Duplicate barcode '{barcode}'."})
                    continue
                seen_barcodes.add(barcode)

            valid_rows.append(
                {
                    "name": name,
                    "sku": (row.get("sku") or "").strip(),
                    "barcode": barcode,
                    "unit_of_measurement": (row.get("unit_of_measurement") or "pcs").strip() or "pcs",
                    "purchase_price": purchase_price,
                    "selling_price": selling_price,
                    "min_stock_level": min_stock,
                }
            )

        if preview:
            return Response(
                {
                    "preview": True,
                    "valid_count": len(valid_rows),
                    "error_count": len(errors),
                    "preview_rows": valid_rows[:50],
                    "errors": errors,
                }
            )

        created_count = 0
        with transaction.atomic():
            for row in valid_rows:
                bc = row.pop("barcode")
                product = Product.objects.create(company=company, **row)
                if bc:
                    ProductBarcode.objects.create(
                        company=company, product=product, barcode=bc, is_internal=False
                    )
                created_count += 1

        return Response(
            {
                "preview": False,
                "created_count": created_count,
                "error_count": len(errors),
                "errors": errors,
            },
            status=status.HTTP_201_CREATED,
        )
