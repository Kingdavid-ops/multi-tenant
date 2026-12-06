import uuid
from django.db import transaction
from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.audit.services import log_audit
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


@extend_schema(methods=["GET"], responses=ProductCategorySerializer(many=True), tags=["Catalog"])
@extend_schema(methods=["POST"], request=ProductCategorySerializer, responses=ProductCategorySerializer, tags=["Catalog"])
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def category_list_create(request, company_id):
    if request.method == "GET":
        company, _ = require_company_permission(request.user, company_id, "product.view")
        categories = ProductCategory.objects.filter(company=company).order_by("name")
        return Response(ProductCategorySerializer(categories, many=True).data)

    company, _ = require_company_permission(request.user, company_id, "product.create")
    serializer = ProductCategorySerializer(data=request.data, context={"company": company})
    serializer.is_valid(raise_exception=True)
    category = serializer.save(company=company)
    return Response(ProductCategorySerializer(category).data, status=status.HTTP_201_CREATED)


@extend_schema(methods=["PATCH"], request=ProductCategorySerializer, responses=ProductCategorySerializer, tags=["Catalog"])
@extend_schema(methods=["DELETE"], tags=["Catalog"])
@api_view(["PATCH", "DELETE"])
@permission_classes([IsAuthenticated])
def category_detail(request, company_id, category_id):
    if request.method == "PATCH":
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

    company, _ = require_company_permission(request.user, company_id, "product.delete")
    category = ProductCategory.objects.filter(id=category_id, company=company).first()
    if not category:
        return Response({"detail": "Category not found."}, status=status.HTTP_404_NOT_FOUND)
    category.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(methods=["GET"], responses=ProductSerializer(many=True), tags=["Catalog"])
@extend_schema(methods=["POST"], request=ProductSerializer, responses=ProductSerializer, tags=["Catalog"])
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def product_list_create(request, company_id):
    if request.method == "GET":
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


@extend_schema(methods=["GET"], responses=ProductSerializer, tags=["Catalog"])
@extend_schema(methods=["PATCH"], request=ProductSerializer, responses=ProductSerializer, tags=["Catalog"])
@extend_schema(methods=["DELETE"], tags=["Catalog"])
@api_view(["GET", "PATCH", "DELETE"])
@permission_classes([IsAuthenticated])
def product_detail(request, company_id, product_id):
    if request.method == "GET":
        company, _ = require_company_permission(request.user, company_id, "product.view")
        product = (
            Product.objects.filter(id=product_id, company=company)
            .prefetch_related("variants", "barcodes")
            .first()
        )
        if not product:
            return Response({"detail": "Product not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(ProductSerializer(product).data)

    if request.method == "PATCH":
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


@extend_schema(request=BarcodeAssignSerializer, responses=ProductBarcodeSerializer, tags=["Catalog"])
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def generate_or_assign_barcode(request, company_id, product_id):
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


@extend_schema(tags=["Catalog"])
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def branch_barcode_lookup(request, branch_id):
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
