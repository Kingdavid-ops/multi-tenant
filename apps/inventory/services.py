from decimal import Decimal
from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.inventory.models import BranchInventory, StockMovement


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
    Atomically lock and update branch inventory, recording an immutable StockMovement.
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
