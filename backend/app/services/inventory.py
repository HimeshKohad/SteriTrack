from decimal import Decimal
import json
from typing import Iterable

from sqlalchemy.orm import Session

from app.models import InventoryTransaction, InventoryTransactionLine, LicensePlate


def record_inventory_change(
    db: Session,
    *,
    actor_id: str,
    process_order_id: str | None,
    transaction_type: str,
    reason: str,
    changes: Iterable[tuple[LicensePlate, str, str, str, str, Decimal, Decimal]],
    details: dict | None = None,
) -> InventoryTransaction:
    """Record before/after state in the same transaction as the LP updates."""
    header = InventoryTransaction(
        actor_id=actor_id,
        process_order_id=process_order_id,
        transaction_type=transaction_type,
        reason=reason,
        details=json.dumps(details or {}, sort_keys=True),
    )
    db.add(header)
    db.flush()
    for lp, before_status, before_location, before_material_id, after_material_id, before_qty, after_qty in changes:
        db.add(
            InventoryTransactionLine(
                transaction_id=header.id,
                lp_id=lp.id,
                before_status=before_status,
                after_status=lp.status,
                before_location=before_location,
                after_location=lp.location_code,
                before_material_id=before_material_id,
                after_material_id=after_material_id,
                before_quantity=before_qty,
                after_quantity=after_qty,
            )
        )
    return header

