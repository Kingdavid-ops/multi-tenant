from decimal import Decimal
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.inventory.models import BranchInventory, StockBatch, StockMovement


@transaction.atomic
def adjust_branch_stock(
    *,
    branch,
    product,
    quantity_delta: Decimal,
    movement_type: str,
    performed_by=None,
    variant=None,
    reference: str = "",
    reason: str = "",
    allow_negative: bool = False,
) -> tuple[BranchInventory, StockMovement]:
    """
    Atomically lock and update branch inventory, applying FEFO batch deduction on sales
    when StockBatch records exist, and recording an immutable StockMovement.
    """
    if product.company_id != branch.company_id:
        raise ValidationError("Product does not belong to this branch's company.")
    if variant and variant.product_id != product.id:
        raise ValidationError("Variant does not belong to the specified product.")

    delta = Decimal(quantity_delta)
    if delta == Decimal("0"):
        raise ValidationError("Quantity change must be non-zero.")

    inv = (
        BranchInventory.objects.select_for_update()
        .filter(branch=branch, product=product, variant=variant)
        .first()
    )
    if inv is None:
        inv = BranchInventory.objects.create(
            branch=branch,
            product=product,
            variant=variant,
            quantity=Decimal("0.000"),
        )
        inv = BranchInventory.objects.select_for_update().get(pk=inv.pk)

    previous_qty = inv.quantity
    new_qty = previous_qty + delta
    if not allow_negative and new_qty < Decimal("0"):
        raise ValidationError(
            f"Insufficient stock for '{product.name}' in '{branch.name}'. Available: {previous_qty}."
        )

    # FEFO batch deduction for sales when batches exist
    if delta < Decimal("0") and movement_type == StockMovement.MovementType.SALE:
        all_batches = StockBatch.objects.select_for_update().filter(
            branch=branch, product=product, variant=variant, quantity__gt=Decimal("0")
        )
        if all_batches.exists():
            today = timezone.localdate()
            sellable_batches = (
                all_batches.filter(is_recalled=False)
                .filter(Q(expiration_date__isnull=True) | Q(expiration_date__gte=today))
                .order_by(F("expiration_date").asc(nulls_last=True), "received_at")
            )
            remaining_to_deduct = -delta
            total_sellable = sum((b.quantity for b in sellable_batches), Decimal("0.000"))
            if total_sellable < remaining_to_deduct:
                raise ValidationError(
                    f"Insufficient non-expired, non-recalled batch stock for '{product.name}'."
                )

            for batch in sellable_batches:
                if remaining_to_deduct <= Decimal("0"):
                    break
                take = min(batch.quantity, remaining_to_deduct)
                batch.quantity -= take
                batch.save(update_fields=["quantity"])
                remaining_to_deduct -= take

    inv.quantity = new_qty
    inv.save(update_fields=["quantity", "updated_at"])

    movement = StockMovement.objects.create(
        company=branch.company,
        branch=branch,
        product=product,
        variant=variant,
        movement_type=movement_type,
        previous_quantity=previous_qty,
        quantity_delta=delta,
        new_quantity=new_qty,
        reference=reference,
        reason=reason,
        performed_by=performed_by,
    )
    return inv, movement


@transaction.atomic
def receive_stock_batch(
    *,
    branch,
    product,
    batch_number: str,
    quantity: Decimal,
    performed_by=None,
    variant=None,
    expiration_date=None,
    cost_price: Decimal | None = None,
    reference: str = "",
    reason: str = "Batch received",
) -> tuple[StockBatch, BranchInventory, StockMovement]:
    """Create or increment a StockBatch and update BranchInventory atomically."""
    qty = Decimal(quantity)
    if qty <= Decimal("0"):
        raise ValidationError("Received batch quantity must be positive.")

    batch = (
        StockBatch.objects.select_for_update()
        .filter(branch=branch, product=product, variant=variant, batch_number=batch_number)
        .first()
    )
    if batch:
        batch.quantity += qty
        if expiration_date is not None:
            batch.expiration_date = expiration_date
        if cost_price is not None:
            batch.cost_price = cost_price
        batch.save(update_fields=["quantity", "expiration_date", "cost_price"])
    else:
        batch = StockBatch.objects.create(
            branch=branch,
            product=product,
            variant=variant,
            batch_number=batch_number,
            quantity=qty,
            expiration_date=expiration_date,
            cost_price=cost_price if cost_price is not None else product.purchase_price,
        )

    inv, movement = adjust_branch_stock(
        branch=branch,
        product=product,
        variant=variant,
        quantity_delta=qty,
        movement_type=StockMovement.MovementType.PURCHASE,
        performed_by=performed_by,
        reference=reference or batch_number,
        reason=reason,
    )
    return batch, inv, movement
