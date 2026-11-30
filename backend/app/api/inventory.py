import json
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    MasterLicensePlate, Batch, InventoryTransaction, InventoryTransactionLine, LicensePlate, Location,
    Material, ProcessOrder, ProcessOrderLP, User,
)
from app.security import allow_roles

router = APIRouter(prefix='/api/inventory', tags=['inventory explorer'])
viewer = allow_roles('ADMINISTRATOR', 'PRODUCTION_OPERATOR', 'QA_SUPERVISOR', 'PRODUCTION_SUPERVISOR', 'QA_OFFICER')


def lp_record(lp, material, batch, location):
    return {
        'id': lp.id, 'lp_number': lp.lp_number, 'material_code': material.code,
        'material_description': material.description, 'batch': batch.lot_code,
        'expiry_date': batch.expiry_date.isoformat() if batch.expiry_date else None,
        'quantity': str(lp.quantity), 'unit': lp.unit, 'location_code': lp.location_code,
        'location_name': location.name, 'status': lp.status, 'parent_mlp_id': lp.parent_mlp_id,
    }


def inventory_query():
    return select(LicensePlate, Material, Batch, Location).join(Material, LicensePlate.material_id == Material.id).join(
        Batch, LicensePlate.batch_id == Batch.id).join(Location, LicensePlate.location_code == Location.code)


@router.get('')
def inventory_list(
    q: str = Query(default='', max_length=80),
    stock_status: str = Query(default='', max_length=30),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(viewer),
):
    statement = inventory_query().where(LicensePlate.status != 'ARCHIVED')
    if q:
        statement = statement.where(or_(*[column.icontains(q, autoescape=True) for column in (
            LicensePlate.lp_number, Material.code, Batch.lot_code, Location.code, Location.name)]))
    if stock_status:
        statement = statement.where(LicensePlate.status == stock_status)
    filtered = statement.subquery()
    total = db.scalar(select(func.count()).select_from(filtered))
    records = db.execute(statement.order_by(LicensePlate.lp_number, LicensePlate.id).offset(offset).limit(limit)).all()
    quantities = db.execute(select(filtered.c.unit, func.sum(filtered.c.quantity)).group_by(filtered.c.unit)).all()
    return {'items': [lp_record(*record) for record in records], 'total': total,
            'quantities': [{'unit': unit, 'quantity': str(quantity)} for unit, quantity in quantities]}


@router.get('/{lp_id}')
def inventory_detail(lp_id: str, db: Session = Depends(get_db), user: User = Depends(viewer)):
    record = db.execute(inventory_query().where(LicensePlate.id == lp_id)).first()
    if not record:
        raise HTTPException(404, 'License plate not found')
    result = lp_record(*record)
    container = db.get(MasterLicensePlate, record[0].parent_mlp_id) if record[0].parent_mlp_id else None
    result['parent_mlp'] = container.mlp_number if container else None
    # Show a bounded, newest-first ledger with source order and actor for each event.
    ledger = db.execute(select(InventoryTransactionLine, InventoryTransaction, User)
        .join(InventoryTransaction, InventoryTransactionLine.transaction_id == InventoryTransaction.id)
        .join(User, InventoryTransaction.actor_id == User.id)
        .where(InventoryTransactionLine.lp_id == lp_id)
        .order_by(InventoryTransaction.occurred_at.desc(), InventoryTransaction.id).limit(100)).all()
    materials = {m.id: m.code for m in db.scalars(select(Material).where(Material.id.in_({
        value for line, _, _ in ledger for value in (line.before_material_id, line.after_material_id)}))).all()}
    result['ledger'] = [{
        'id': line.id, 'type': tx.transaction_type, 'actor': actor.display_name,
        'at': tx.occurred_at.isoformat(), 'reason': tx.reason, 'details': json.loads(tx.details),
        'before_status': line.before_status, 'after_status': line.after_status,
        'before_location': line.before_location, 'after_location': line.after_location,
        'before_material': materials[line.before_material_id], 'after_material': materials[line.after_material_id],
        'before_quantity': str(line.before_quantity), 'after_quantity': str(line.after_quantity),
    } for line, tx, actor in ledger]
    result['orders'] = [{'id': order.id, 'order_number': order.order_number, 'status': order.status}
        for order in db.scalars(select(ProcessOrder).join(ProcessOrderLP, ProcessOrderLP.process_order_id == ProcessOrder.id)
            .where(ProcessOrderLP.lp_id == lp_id).order_by(ProcessOrder.created_at.desc()).limit(50)).all()]
    return result
