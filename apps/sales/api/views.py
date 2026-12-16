import uuid
from decimal import Decimal
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import log_audit
from apps.branding.models import CompanyBranding
from apps.catalog.models import Product, ProductVariant
from apps.inventory.models import BranchInventory, InventoryLoss, StockMovement
from apps.inventory.services import adjust_branch_stock
from apps.permissions.services import (
    get_company_and_membership,
    has_branch_permission,
    require_branch_permission,
)
from apps.sales.api.serializer import (
    CashierShiftSerializer,
    CloseShiftSerializer,
    CreateReturnSerializer,
    CustomerSerializer,
    ExpenseSerializer,
    OpenShiftSerializer,
    POSCheckoutSerializer,
    POSDeviceSerializer,
    PrinterSerializer,
    ProductReturnSerializer,
    ReceiptSerializer,
    SaleSerializer,
)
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


class POSCheckoutView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=POSCheckoutSerializer, responses=SaleSerializer, tags=["POS & Sales"])
    def post(self, request, branch_id):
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

            customer_obj = None
            if data.get("customer_id"):
                customer_obj = Customer.objects.filter(
                    id=data["customer_id"], company=branch.company
                ).first()
                if not customer_obj:
                    return Response(
                        {"detail": "Customer not found in this company."},
                        status=status.HTTP_404_NOT_FOUND,
                    )

            sale_ref = f"SALE-{uuid.uuid4().hex[:12].upper()}"
            sale = Sale.objects.create(
                company=branch.company,
                branch=branch,
                cashier=request.user,
                reference=sale_ref,
                idempotency_key=idem_key,
                pos_device_id=data.get("pos_device_id", ""),
                customer=customer_obj,
                customer_name=customer_obj.name if customer_obj else data.get("customer_name", ""),
                customer_phone=customer_obj.phone_number if customer_obj else data.get("customer_phone", ""),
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

            if customer_obj:
                customer_obj.total_spent += total_amount
                customer_obj.save(update_fields=["total_spent"])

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


class BranchSalesListView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=SaleSerializer(many=True), tags=["POS & Sales"])
    def get(self, request, branch_id):
        branch, _, _ = require_branch_permission(request.user, branch_id, "sale.view")
        qs = (
            Sale.objects.filter(branch=branch)
            .select_related("receipt", "cashier")
            .prefetch_related("items", "payments")
            .order_by("-created_at")
        )
        return Response(SaleSerializer(qs[:100], many=True).data)


class SaleDetailView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=SaleSerializer, tags=["POS & Sales"])
    def get(self, request, sale_id):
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


class ReceiptDetailView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=ReceiptSerializer, tags=["Receipts"])
    def get(self, request, receipt_number):
        receipt = Receipt.objects.select_related("sale", "sale__branch", "sale__company").filter(
            receipt_number=receipt_number
        ).first()
        if not receipt:
            return Response({"detail": "Receipt not found."}, status=status.HTTP_404_NOT_FOUND)
        require_branch_permission(request.user, receipt.sale.branch_id, "sale.view")
        return Response(ReceiptSerializer(receipt).data)


class ReceiptReprintView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=ReceiptSerializer, tags=["Receipts"])
    def post(self, request, receipt_number):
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


class PublicReceiptVerifyView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(responses=dict, tags=["Receipts"])
    def get(self, request, verification_token):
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


# ---- Customers ----

class CompanyCustomersView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=CustomerSerializer(many=True), tags=["Customers"])
    def get(self, request, company_id):
        company, _ = get_company_and_membership(request.user, company_id)
        qs = Customer.objects.filter(company=company).order_by("name")
        search = request.query_params.get("search", "").strip()
        if search:
            qs = qs.filter(name__icontains=search) | qs.filter(phone_number__icontains=search)
        return Response(CustomerSerializer(qs, many=True).data)

    @extend_schema(request=CustomerSerializer, responses=CustomerSerializer, tags=["Customers"])
    def post(self, request, company_id):
        company, _ = get_company_and_membership(request.user, company_id)
        serializer = CustomerSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        customer = serializer.save(company=company)
        return Response(CustomerSerializer(customer).data, status=status.HTTP_201_CREATED)


class CustomerPurchasesView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=SaleSerializer(many=True), tags=["Customers"])
    def get(self, request, customer_id):
        customer = Customer.objects.filter(id=customer_id).first()
        if not customer:
            return Response({"detail": "Customer not found."}, status=status.HTTP_404_NOT_FOUND)
        get_company_and_membership(request.user, customer.company_id)
        sales = (
            Sale.objects.filter(customer=customer)
            .select_related("receipt", "cashier")
            .prefetch_related("items", "payments")
            .order_by("-created_at")
        )
        return Response(SaleSerializer(sales, many=True).data)


# ---- Returns & Refunds ----

class BranchReturnsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=ProductReturnSerializer(many=True), tags=["Returns & Refunds"])
    def get(self, request, branch_id):
        branch, _, _ = require_branch_permission(request.user, branch_id, "sale.view")
        returns = (
            ProductReturn.objects.filter(branch=branch)
            .select_related("product", "refund")
            .order_by("-created_at")
        )
        return Response(ProductReturnSerializer(returns, many=True).data)

    @extend_schema(request=CreateReturnSerializer, responses=ProductReturnSerializer, tags=["Returns & Refunds"])
    def post(self, request, branch_id):
        branch, _, _ = require_branch_permission(request.user, branch_id, "pos.refund")
        serializer = CreateReturnSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        sale = Sale.objects.filter(id=data["sale_id"], branch=branch).first()
        if not sale:
            return Response({"detail": "Original sale not found in this branch."}, status=status.HTTP_404_NOT_FOUND)

        product = Product.objects.filter(id=data["product_id"], company=branch.company).first()
        if not product:
            return Response({"detail": "Product not found in company."}, status=status.HTTP_404_NOT_FOUND)

        variant = None
        if data.get("variant_id"):
            variant = ProductVariant.objects.filter(id=data["variant_id"], product=product).first()

        with transaction.atomic():
            ret = ProductReturn.objects.create(
                company=branch.company,
                branch=branch,
                sale=sale,
                product=product,
                variant=variant,
                quantity=data["quantity"],
                condition=data["condition"],
                return_to_stock=(
                    data["return_to_stock"] and data["condition"] == ProductReturn.Condition.SELLABLE
                ),
                reason=data.get("reason", ""),
                processed_by=request.user,
            )

            if ret.return_to_stock:
                adjust_branch_stock(
                    branch=branch,
                    product=product,
                    variant=variant,
                    quantity_delta=data["quantity"],
                    movement_type=StockMovement.MovementType.RETURN,
                    performed_by=request.user,
                    reference=sale.reference,
                    reason=f"Customer return: {data.get('reason', '')}",
                )
            else:
                loss_type = (
                    InventoryLoss.LossType.EXPIRED
                    if data["condition"] == ProductReturn.Condition.EXPIRED
                    else InventoryLoss.LossType.DEFECTIVE_RETURN
                )
                InventoryLoss.objects.create(
                    company=branch.company,
                    branch=branch,
                    product=product,
                    variant=variant,
                    loss_type=loss_type,
                    quantity=data["quantity"],
                    estimated_value=(data["quantity"] * product.purchase_price).quantize(Decimal("0.01")),
                    reason=data.get("reason", "Returned non-sellable item"),
                    recorded_by=request.user,
                )

            if data["refund_amount"] > Decimal("0.00"):
                Refund.objects.create(
                    company=branch.company,
                    branch=branch,
                    sale=sale,
                    product_return=ret,
                    reference=f"RFD-{uuid.uuid4().hex[:10].upper()}",
                    amount=data["refund_amount"],
                    method=data["refund_method"],
                    status=Refund.Status.COMPLETED,
                    requested_by=request.user,
                    approved_by=request.user,
                )
                if data["refund_amount"] >= sale.total_amount:
                    sale.payment_status = Sale.PaymentStatus.REFUNDED
                    sale.save(update_fields=["payment_status"])

            log_audit(
                company=branch.company,
                branch=branch,
                user=request.user,
                action="sale.refund_processed",
                target_model="ProductReturn",
                target_id=ret.id,
                metadata={
                    "sale_reference": sale.reference,
                    "condition": ret.condition,
                    "returned_to_stock": ret.return_to_stock,
                    "refund_amount": str(data["refund_amount"]),
                },
            )

        ret.refresh_from_db()
        return Response(ProductReturnSerializer(ret).data, status=status.HTTP_201_CREATED)


# ---- Cashier Shifts ----

class BranchShiftsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=CashierShiftSerializer(many=True), tags=["Cashier Shifts"])
    def get(self, request, branch_id):
        branch, _, _ = require_branch_permission(request.user, branch_id, "sale.view")
        shifts = CashierShift.objects.filter(branch=branch).select_related("cashier")
        return Response(CashierShiftSerializer(shifts, many=True).data)


class OpenShiftView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=OpenShiftSerializer, responses=CashierShiftSerializer, tags=["Cashier Shifts"])
    def post(self, request, branch_id):
        branch, _, _ = require_branch_permission(request.user, branch_id, "pos.sell")
        if CashierShift.objects.filter(
            branch=branch, cashier=request.user, status=CashierShift.Status.OPEN
        ).exists():
            return Response(
                {"detail": "You already have an open shift on this branch."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = OpenShiftSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        device = None
        if serializer.validated_data.get("pos_device_id"):
            device = POSDevice.objects.filter(
                id=serializer.validated_data["pos_device_id"], branch=branch
            ).first()

        shift = CashierShift.objects.create(
            company=branch.company,
            branch=branch,
            cashier=request.user,
            pos_device=device,
            opening_cash=serializer.validated_data["opening_cash"],
            expected_cash=serializer.validated_data["opening_cash"],
        )
        return Response(CashierShiftSerializer(shift).data, status=status.HTTP_201_CREATED)


class CloseShiftView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=CloseShiftSerializer, responses=CashierShiftSerializer, tags=["Cashier Shifts"])
    def post(self, request, shift_id):
        shift = CashierShift.objects.filter(id=shift_id).first()
        if not shift:
            return Response({"detail": "Shift not found."}, status=status.HTTP_404_NOT_FOUND)
        branch, company_membership, _ = require_branch_permission(request.user, shift.branch_id, "pos.sell")
        if shift.cashier_id != request.user.id and not company_membership.is_owner:
            return Response({"detail": "You can only close your own shift."}, status=status.HTTP_403_FORBIDDEN)
        if shift.status != CashierShift.Status.OPEN:
            return Response({"detail": "Shift is already closed."}, status=status.HTTP_400_BAD_REQUEST)

        serializer = CloseShiftSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        now = timezone.now()

        cash_in = (
            Payment.objects.filter(
                sale__branch=branch,
                sale__cashier=shift.cashier,
                method=Payment.Method.CASH,
                created_at__gte=shift.opened_at,
                created_at__lte=now,
            ).aggregate(total=Sum("amount"))["total"]
            or Decimal("0.00")
        )
        cash_out = (
            Refund.objects.filter(
                branch=branch,
                method=Payment.Method.CASH,
                created_at__gte=shift.opened_at,
                created_at__lte=now,
            ).aggregate(total=Sum("amount"))["total"]
            or Decimal("0.00")
        )

        expected = shift.opening_cash + cash_in - cash_out
        actual = serializer.validated_data["actual_cash"]
        shift.expected_cash = expected
        shift.actual_cash = actual
        shift.discrepancy = actual - expected
        shift.closed_at = now
        shift.status = CashierShift.Status.CLOSED
        shift.save(
            update_fields=["expected_cash", "actual_cash", "discrepancy", "closed_at", "status"]
        )
        return Response(CashierShiftSerializer(shift).data)


class ApproveShiftView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=CashierShiftSerializer, tags=["Cashier Shifts"])
    def post(self, request, shift_id):
        shift = CashierShift.objects.filter(id=shift_id).first()
        if not shift:
            return Response({"detail": "Shift not found."}, status=status.HTTP_404_NOT_FOUND)
        require_branch_permission(request.user, shift.branch_id, "report.view_branch")
        if shift.status != CashierShift.Status.CLOSED:
            return Response({"detail": "Shift must be closed before approval."}, status=status.HTTP_400_BAD_REQUEST)
        shift.status = CashierShift.Status.APPROVED
        shift.approved_by = request.user
        shift.save(update_fields=["status", "approved_by"])
        return Response(CashierShiftSerializer(shift).data)


# ---- Expenses ----

class BranchExpensesView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=ExpenseSerializer(many=True), tags=["Expenses"])
    def get(self, request, branch_id):
        branch, _, _ = require_branch_permission(request.user, branch_id, "report.view_branch")
        expenses = Expense.objects.filter(branch=branch)
        return Response(ExpenseSerializer(expenses, many=True).data)

    @extend_schema(request=ExpenseSerializer, responses=ExpenseSerializer, tags=["Expenses"])
    def post(self, request, branch_id):
        branch, _, _ = require_branch_permission(request.user, branch_id, "report.view_branch")
        serializer = ExpenseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        expense = serializer.save(company=branch.company, branch=branch, recorded_by=request.user)
        return Response(ExpenseSerializer(expense).data, status=status.HTTP_201_CREATED)


# ---- Printers & POS Devices ----

class BranchPrintersView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=PrinterSerializer(many=True), tags=["Printers & POS Devices"])
    def get(self, request, branch_id):
        branch, _, _ = require_branch_permission(request.user, branch_id, "pos.sell")
        return Response(PrinterSerializer(Printer.objects.filter(branch=branch), many=True).data)

    @extend_schema(request=PrinterSerializer, responses=PrinterSerializer, tags=["Printers & POS Devices"])
    def post(self, request, branch_id):
        branch, _, _ = require_branch_permission(request.user, branch_id, "pos.sell")
        serializer = PrinterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        printer = serializer.save(company=branch.company, branch=branch)
        return Response(PrinterSerializer(printer).data, status=status.HTTP_201_CREATED)


class BranchPOSDevicesView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=POSDeviceSerializer(many=True), tags=["Printers & POS Devices"])
    def get(self, request, branch_id):
        branch, _, _ = require_branch_permission(request.user, branch_id, "pos.sell")
        return Response(POSDeviceSerializer(POSDevice.objects.filter(branch=branch), many=True).data)

    @extend_schema(request=POSDeviceSerializer, responses=POSDeviceSerializer, tags=["Printers & POS Devices"])
    def post(self, request, branch_id):
        branch, _, _ = require_branch_permission(request.user, branch_id, "pos.sell")
        serializer = POSDeviceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        device = serializer.save(company=branch.company, branch=branch)
        return Response(POSDeviceSerializer(device).data, status=status.HTTP_201_CREATED)
