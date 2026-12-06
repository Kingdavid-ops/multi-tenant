import uuid
from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from apps.audit.services import log_audit
from apps.branding.models import CompanyBranding
from apps.catalog.models import Product, ProductVariant
from apps.inventory.models import BranchInventory, StockMovement
from apps.inventory.services import adjust_branch_stock
from apps.permissions.services import has_branch_permission, require_branch_permission
from apps.sales.api.serializer import POSCheckoutSerializer, ReceiptSerializer, SaleSerializer
from apps.sales.models import Payment, Receipt, Sale, SaleItem


@extend_schema(request=POSCheckoutSerializer, responses=SaleSerializer, tags=["POS & Sales"])
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def pos_checkout(request, branch_id):
    branch, company_membership, branch_membership = require_branch_permission(
        request.user, branch_id, "pos.sell"
    )
    if not branch.is_active:
        return Response(
            {"detail": "Cannot process sales on a deactivated branch."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    serializer = POSCheckoutSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data

    idem_key = data.get("idempotency_key", "").strip() or None
    if idem_key:
        existing_sale = (
            Sale.objects.filter(branch=branch, idempotency_key=idem_key)
            .prefetch_related("items", "payments")
            .select_related("receipt", "cashier")
            .first()
        )
        if existing_sale:
            return Response(SaleSerializer(existing_sale).data, status=status.HTTP_200_OK)

    has_any_discount = data["discount_total"] > Decimal("0.00") or any(
        item["discount_amount"] > Decimal("0.00") for item in data["items"]
    )
    if has_any_discount and not has_branch_permission(
        company_membership, branch_membership, "pos.discount"
    ):
        return Response(
            {"detail": "Missing required permission to apply discounts: pos.discount"},
            status=status.HTTP_403_FORBIDDEN,
        )

    with transaction.atomic():
        subtotal = Decimal("0.00")
        item_discounts = Decimal("0.00")
        prepared_items = []

        for entry in data["items"]:
            product = Product.objects.filter(
                id=entry["product_id"], company=branch.company, is_active=True
            ).first()
            if not product:
                return Response(
                    {"detail": f"Active product {entry['product_id']} not found in company."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            variant = None
            if entry.get("variant_id"):
                variant = ProductVariant.objects.filter(
                    id=entry["variant_id"], product=product, is_active=True
                ).first()
                if not variant:
                    return Response(
                        {"detail": f"Active variant {entry['variant_id']} not found."},
                        status=status.HTTP_404_NOT_FOUND,
                    )

            qty = entry["quantity"]
            if not product.allow_fractional_quantity and qty % 1 != 0:
                return Response(
                    {"detail": f"Product '{product.name}' does not allow fractional quantities."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            inv = BranchInventory.objects.filter(
                branch=branch, product=product, variant=variant
            ).first()

            unit_price = product.selling_price
            purchase_price = product.purchase_price
            if variant:
                if variant.selling_price_override is not None:
                    unit_price = variant.selling_price_override
                if variant.purchase_price_override is not None:
                    purchase_price = variant.purchase_price_override
            if inv and inv.selling_price_override is not None:
                unit_price = inv.selling_price_override

            gross_line = (unit_price * qty).quantize(Decimal("0.01"))
            disc = entry["discount_amount"]
            if disc > gross_line:
                return Response(
                    {"detail": f"Discount exceeds line total for '{product.name}'."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            line_total = gross_line - disc
            subtotal += gross_line
            item_discounts += disc

            prepared_items.append(
                {
                    "product": product,
                    "variant": variant,
                    "product_name": f"{product.name} ({variant.name})" if variant else product.name,
                    "quantity": qty,
                    "unit_price": unit_price,
                    "purchase_price_snapshot": purchase_price,
                    "discount_amount": disc,
                    "line_total": line_total,
                }
            )

        discount_total = item_discounts + data["discount_total"]
        tax_total = data["tax_total"]
        total_amount = subtotal - discount_total + tax_total
        if total_amount < Decimal("0.00"):
            return Response(
                {"detail": "Total discount cannot exceed subtotal + tax."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        amount_paid = sum((p["amount"] for p in data["payments"]), Decimal("0.00"))
        if amount_paid < total_amount:
            return Response(
                {
                    "detail": f"Insufficient payment. Total is {total_amount}, received {amount_paid}."
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        change_given = (amount_paid - total_amount).quantize(Decimal("0.01"))

        sale_ref = f"SALE-{uuid.uuid4().hex[:12].upper()}"
        sale = Sale.objects.create(
            company=branch.company,
            branch=branch,
            cashier=request.user,
            reference=sale_ref,
            idempotency_key=idem_key,
            pos_device_id=data.get("pos_device_id", ""),
            customer_name=data.get("customer_name", ""),
            customer_phone=data.get("customer_phone", ""),
            subtotal=subtotal,
            discount_total=discount_total,
            tax_total=tax_total,
            total_amount=total_amount,
            amount_paid=amount_paid,
            change_given=change_given,
            payment_status=Sale.PaymentStatus.PAID,
            status=Sale.Status.COMPLETED,
        )

        receipt_items = []
        for p_item in prepared_items:
            SaleItem.objects.create(sale=sale, **p_item)
            adjust_branch_stock(
                branch=branch,
                product=p_item["product"],
                variant=p_item["variant"],
                quantity_delta=-p_item["quantity"],
                movement_type=StockMovement.MovementType.SALE,
                performed_by=request.user,
                reference=sale_ref,
                reason="POS Sale",
            )
            receipt_items.append(
                {
                    "name": p_item["product_name"],
                    "quantity": str(p_item["quantity"]),
                    "unit_price": str(p_item["unit_price"]),
                    "discount": str(p_item["discount_amount"]),
                    "line_total": str(p_item["line_total"]),
                }
            )

        receipt_payments = []
        for pay in data["payments"]:
            Payment.objects.create(
                sale=sale,
                method=pay["method"],
                amount=pay["amount"],
                reference=pay.get("reference", ""),
                is_gateway_verified=False,
                status=Sale.PaymentStatus.PAID,
            )
            receipt_payments.append(
                {
                    "method": pay["method"],
                    "amount": str(pay["amount"]),
                    "reference": pay.get("reference", ""),
                }
            )

        branding = CompanyBranding.objects.filter(company=branch.company).first()
        receipt_number = f"RCP-{uuid.uuid4().hex[:10].upper()}"
        verification_token = uuid.uuid4().hex
        cashier_name = request.user.get_full_name() or request.user.email

        snapshot = {
            "company_name": branch.company.name,
            "company_logo": branding.logo_url if branding else "",
            "contact_email": branding.contact_email if branding else "",
            "contact_phone": branding.contact_phone if branding else "",
            "receipt_header": branding.receipt_header if branding else "",
            "receipt_footer": branding.receipt_footer if branding else "Thank you for your patronage!",
            "branch_name": branch.name,
            "branch_address": branch.address,
            "receipt_number": receipt_number,
            "transaction_reference": sale_ref,
            "date_time": timezone.now().isoformat(),
            "cashier": cashier_name,
            "customer_name": sale.customer_name,
            "items": receipt_items,
            "subtotal": str(subtotal),
            "discount_total": str(discount_total),
            "tax_total": str(tax_total),
            "total_amount": str(total_amount),
            "amount_paid": str(amount_paid),
            "change_given": str(change_given),
            "payments": receipt_payments,
        }

        Receipt.objects.create(
            sale=sale,
            receipt_number=receipt_number,
            verification_token=verification_token,
            snapshot=snapshot,
        )

        log_audit(
            company=branch.company,
            branch=branch,
            user=request.user,
            action="sale.completed",
            target_model="Sale",
            target_id=sale.id,
            device_info=sale.pos_device_id,
            metadata={
                "reference": sale_ref,
                "receipt_number": receipt_number,
                "total_amount": str(total_amount),
            },
        )

    sale.refresh_from_db()
    return Response(SaleSerializer(sale).data, status=status.HTTP_201_CREATED)


@extend_schema(responses=SaleSerializer(many=True), tags=["POS & Sales"])
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def branch_sales_list(request, branch_id):
    branch, _, _ = require_branch_permission(request.user, branch_id, "sale.view")
    qs = (
        Sale.objects.filter(branch=branch)
        .select_related("receipt", "cashier")
        .prefetch_related("items", "payments")
        .order_by("-created_at")
    )
    return Response(SaleSerializer(qs[:100], many=True).data)


@extend_schema(responses=SaleSerializer, tags=["POS & Sales"])
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def sale_detail(request, sale_id):
    sale = (
        Sale.objects.select_related("branch", "company", "receipt", "cashier")
        .prefetch_related("items", "payments")
        .filter(id=sale_id)
        .first()
    )
    if not sale:
        return Response({"detail": "Sale not found."}, status=status.HTTP_404_NOT_FOUND)
    require_branch_permission(request.user, sale.branch_id, "sale.view")
    return Response(SaleSerializer(sale).data)


@extend_schema(responses=ReceiptSerializer, tags=["Receipts"])
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def receipt_detail(request, receipt_number):
    receipt = Receipt.objects.select_related("sale", "sale__branch", "sale__company").filter(
        receipt_number=receipt_number
    ).first()
    if not receipt:
        return Response({"detail": "Receipt not found."}, status=status.HTTP_404_NOT_FOUND)
    require_branch_permission(request.user, receipt.sale.branch_id, "sale.view")
    return Response(ReceiptSerializer(receipt).data)


@extend_schema(tags=["Receipts"])
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def receipt_reprint(request, receipt_number):
    receipt = Receipt.objects.select_related("sale", "sale__branch").filter(
        receipt_number=receipt_number
    ).first()
    if not receipt:
        return Response({"detail": "Receipt not found."}, status=status.HTTP_404_NOT_FOUND)
    require_branch_permission(request.user, receipt.sale.branch_id, "receipt.reprint")

    receipt.reprint_count += 1
    receipt.save(update_fields=["reprint_count"])
    data = ReceiptSerializer(receipt).data
    data["is_reprint"] = True
    return Response(data, status=status.HTTP_200_OK)


@extend_schema(tags=["Receipts"])
@api_view(["GET"])
@permission_classes([AllowAny])
def public_receipt_verify(request, verification_token):
    receipt = Receipt.objects.select_related("sale", "sale__company", "sale__branch").filter(
        verification_token=verification_token
    ).first()
    if not receipt:
        return Response({"valid": False, "detail": "Receipt not found."}, status=status.HTTP_404_NOT_FOUND)

    snap = receipt.snapshot or {}
    return Response(
        {
            "valid": True,
            "receipt_number": receipt.receipt_number,
            "transaction_reference": receipt.sale.reference,
            "company_name": snap.get("company_name", receipt.sale.company.name),
            "branch_name": snap.get("branch_name", receipt.sale.branch.name),
            "date_time": snap.get("date_time", receipt.created_at.isoformat()),
            "total_amount": str(receipt.sale.total_amount),
            "payment_status": receipt.sale.payment_status,
            "items": snap.get("items", []),
        }
    )
