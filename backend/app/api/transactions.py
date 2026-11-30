"""Explicit warehouse operations; balances and ledger entries commit together."""
import json
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (Batch, InventoryTransaction, InventoryTransactionLine, LicensePlate,
                        Location, MasterLicensePlate, Material, ProcessOrder, ProcessOrderLP, User)
from app.security import allow_roles
from app.services.audit import record_audit
from app.services.inventory import record_inventory_change

router = APIRouter(prefix='/api/transactions', tags=['LP transactions'])
reader = allow_roles('ADMINISTRATOR', 'PRODUCTION_OPERATOR', 'QA_SUPERVISOR', 'PRODUCTION_SUPERVISOR', 'QA_OFFICER')
writer = allow_roles('ADMINISTRATOR', 'PRODUCTION_OPERATOR')
TYPES = ['LP_MOVE', 'LP_SPLIT', 'LP_MERGE', 'MLP_PACK', 'MLP_UNPACK', 'MLP_MOVE']
MAX_QUANTITY = Decimal('99999999999.999')


class TransactionRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    operation: Literal['MOVE_LP', 'SPLIT_LP', 'MERGE_LP', 'UNPACK_LP', 'MOVE_MLP']
    source_lp: str = Field(default='', max_length=60)
    source_mlp: str = Field(default='', max_length=60)
    destination_type: Literal['LP', 'MLP'] = 'LP'
    destination: str = Field(default='', max_length=60)
    destination_location: str = Field(default='', max_length=50)
    new_lp: str = Field(default='', max_length=60)
    quantity: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=3)
    reason: str = Field(min_length=5, max_length=200)


def required(value, label):
    if not value:
        raise HTTPException(422, f'{label} is required')
    return value


def lock_lps(db, numbers):
    rows = list(db.scalars(select(LicensePlate).where(LicensePlate.lp_number.in_(numbers))
                           .order_by(LicensePlate.id).with_for_update()))
    found = {lp.lp_number: lp for lp in rows}
    missing = sorted(set(numbers) - found.keys())
    if missing:
        raise HTTPException(404, 'LP does not exist: ' + ', '.join(missing))
    return found


def lock_mlp(db, number):
    mlp = db.scalar(select(MasterLicensePlate).where(MasterLicensePlate.mlp_number == number).with_for_update())
    if not mlp or not mlp.active:
        raise HTTPException(404, f'MLP does not exist or is archived: {number}')
    return mlp


def eligible(db, lp, grouped=False, allow_empty=False):
    if lp.status != 'AVAILABLE' or (lp.quantity <= 0 and not allow_empty):
        raise HTTPException(409, f'{lp.lp_number} must contain positive Available stock')
    if lp.parent_mlp_id and not grouped:
        raise HTTPException(409, f'{lp.lp_number} belongs to an MLP; unpack it first or move the entire MLP')
    order = db.scalar(select(ProcessOrder.order_number).join(ProcessOrderLP, ProcessOrderLP.process_order_id == ProcessOrder.id)
        .where(ProcessOrderLP.lp_id == lp.id, ProcessOrder.status.in_(['IN_PROGRESS', 'COMPLETED'])).limit(1))
    if order:
        raise HTTPException(409, f'{lp.lp_number} is controlled by process order {order}; use Load management')
    if not db.get(Material, lp.material_id).active or not db.get(Batch, lp.batch_id).active:
        raise HTTPException(409, f'{lp.lp_number} references archived material or batch')
    active_location(db, lp.location_code)


def active_location(db, code):
    location = db.scalar(select(Location).where(Location.code == code))
    if not location or not location.active:
        raise HTTPException(404, f'Location does not exist or is archived: {code}')
    return location


def before(lp):
    return (lp.status, lp.location_code, lp.material_id, lp.quantity)


@router.post('')
def execute_transaction(change: TransactionRequest, db: Session = Depends(get_db), user: User = Depends(writer)):
    operation = change.operation
    container = None
    if operation == 'MOVE_MLP':
        container = lock_mlp(db, required(change.source_mlp, 'MLP'))
        lps = list(db.scalars(select(LicensePlate).where(LicensePlate.parent_mlp_id == container.id)
                             .order_by(LicensePlate.id).with_for_update()))
        if not lps:
            raise HTTPException(409, 'This MLP is empty; set its location through Master Data')
        for lp in lps:
            eligible(db, lp, grouped=True)
    else:
        source_number = required(change.source_lp, 'Source LP')
        if operation == 'MERGE_LP':
            required(change.destination, 'Destination LP or MLP')
            if change.destination_type == 'MLP':
                container = lock_mlp(db, change.destination)
        # Containers always lock before LPs. Unpack reads parent once, then verifies after acquiring locks.
        if operation == 'UNPACK_LP':
            parent_id = db.scalar(select(LicensePlate.parent_mlp_id).where(LicensePlate.lp_number == source_number))
            if parent_id:
                container = db.scalar(select(MasterLicensePlate).where(MasterLicensePlate.id == parent_id).with_for_update())
        numbers = [source_number]
        if operation == 'MERGE_LP' and change.destination_type == 'LP':
            if source_number == change.destination:
                raise HTTPException(422, 'Source and destination LP must be different')
            numbers.append(change.destination)
        locked = lock_lps(db, numbers)
        source = locked[source_number]
        lps = list(locked.values())
        for lp in lps:
            eligible(db, lp, grouped=operation == 'UNPACK_LP',
                     allow_empty=operation == 'MERGE_LP' and change.destination_type == 'LP' and lp.lp_number == change.destination)
    states = {lp.id: before(lp) for lp in lps}
    details = {'operation': operation, 'source': change.source_mlp if operation == 'MOVE_MLP' else change.source_lp}
    tx_type = ''
    if operation in ('MOVE_LP', 'MOVE_MLP'):
        target = required(change.destination_location, 'Destination location')
        active_location(db, target)
        if all(lp.location_code == target for lp in lps):
            raise HTTPException(409, 'Stock is already at the destination location')
        if container and any(lp.location_code != container.location_code for lp in lps):
            raise HTTPException(409, 'MLP member locations are inconsistent; movement cancelled')
        for lp in lps:
            lp.location_code = target
        if container:
            container.location_code = target
            container.version += 1
        tx_type = 'MLP_MOVE' if container else 'LP_MOVE'
        details['destination_location'] = target
    elif operation == 'SPLIT_LP':
        new_number = required(change.new_lp, 'New LP number')
        if len(new_number) < 2:
            raise HTTPException(422, 'New LP number must have at least two characters')
        if change.quantity is None:
            raise HTTPException(422, 'Split quantity is required')
        if change.quantity >= source.quantity:
            raise HTTPException(409, 'Split quantity must be smaller than the source balance')
        if db.scalar(select(LicensePlate.id).where(LicensePlate.lp_number == new_number)):
            raise HTTPException(409, 'New LP number already exists')
        new = LicensePlate(lp_number=new_number, material_id=source.material_id, batch_id=source.batch_id,
                           quantity=change.quantity, unit=source.unit, location_code=source.location_code, status='AVAILABLE')
        db.add(new)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, 'New LP number already exists; no stock was changed')
        source.quantity -= change.quantity
        lps.append(new)
        states[new.id] = ('EMPTY', new.location_code, new.material_id, Decimal(0))
        tx_type = 'LP_SPLIT'
        details.update(destination=new_number, quantity=str(change.quantity))
    elif operation == 'MERGE_LP' and container:
        active_location(db, container.location_code)
        if source.location_code != container.location_code:
            raise HTTPException(409, 'Source LP and destination MLP must be at the same location')
        source.parent_mlp_id = container.id
        container.version += 1
        tx_type = 'MLP_PACK'
        details.update(destination=container.mlp_number, destination_type='MLP', quantity=str(source.quantity))
    elif operation == 'MERGE_LP':
        destination = locked[change.destination]
        if (source.material_id, source.batch_id, source.unit, source.location_code) != (
            destination.material_id, destination.batch_id, destination.unit, destination.location_code):
            raise HTTPException(409, 'LP merge requires identical material, batch, unit, and location')
        if source.quantity + destination.quantity > MAX_QUANTITY:
            raise HTTPException(409, 'Merged quantity exceeds the supported balance limit')
        details.update(destination=destination.lp_number, destination_type='LP', quantity=str(source.quantity))
        destination.quantity += source.quantity
        source.quantity = Decimal(0)
        source.status = 'DEPLETED'
        tx_type = 'LP_MERGE'
    elif operation == 'UNPACK_LP':
        if not container or source.parent_mlp_id != container.id:
            raise HTTPException(409, 'LP is not in this MLP or membership changed; refresh and try again')
        details.update(from_mlp=container.mlp_number, quantity=str(source.quantity))
        source.parent_mlp_id = None
        container.version += 1
        tx_type = 'MLP_UNPACK'
    for lp in lps:
        lp.version += 1
    transaction = record_inventory_change(db, actor_id=user.id, process_order_id=None, transaction_type=tx_type,
        reason=change.reason, details=details,
        changes=[(lp, states[lp.id][0], states[lp.id][1], states[lp.id][2], lp.material_id,
                  states[lp.id][3], lp.quantity) for lp in lps])
    for lp in lps:
        record_audit(db, actor_id=user.id, entity_type='LICENSE_PLATE', entity_id=lp.id, action=tx_type,
                     details=details | {'reason': change.reason, 'transaction_id': transaction.id,
                                       'before_quantity': str(states[lp.id][3]), 'after_quantity': str(lp.quantity)})
    if container:
        record_audit(db, actor_id=user.id, entity_type='MLPS', entity_id=container.id, action=tx_type,
                     details=details | {'reason': change.reason, 'transaction_id': transaction.id})
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'A record changed or its identifier already exists; no transaction was committed')
    return {'id': transaction.id, 'type': tx_type, 'details': details,
            'balances': [{'lp_number': lp.lp_number, 'quantity': str(lp.quantity), 'unit': lp.unit,
                          'location': lp.location_code, 'status': lp.status} for lp in lps]}


@router.get('/references')
def references(kind: Literal['LP', 'MLP', 'LOCATION'], q: str = Query(default='', max_length=80),
               db: Session = Depends(get_db), user: User = Depends(reader)):
    if kind == 'LP':
        records = db.scalars(select(LicensePlate).where(LicensePlate.lp_number.icontains(q, autoescape=True),
            LicensePlate.status != 'ARCHIVED').order_by(LicensePlate.lp_number).limit(30))
        return [{'value': lp.lp_number, 'label': f'{lp.quantity} {lp.unit} · {lp.location_code} · {lp.status}'} for lp in records]
    if kind == 'MLP':
        records = db.scalars(select(MasterLicensePlate).where(MasterLicensePlate.mlp_number.icontains(q, autoescape=True),
            MasterLicensePlate.active.is_(True)).order_by(MasterLicensePlate.mlp_number).limit(30))
        return [{'value': mlp.mlp_number, 'label': mlp.location_code} for mlp in records]
    records = db.scalars(select(Location).where(Location.active.is_(True), or_(Location.code.icontains(q, autoescape=True),
        Location.name.icontains(q, autoescape=True))).order_by(Location.code).limit(30))
    return [{'value': loc.code, 'label': loc.name} for loc in records]


@router.get('')
def history(q: str = Query(default='', max_length=80), offset: int = Query(default=0, ge=0),
            db: Session = Depends(get_db), user: User = Depends(reader)):
    from sqlalchemy import func
    query = select(InventoryTransaction, User).join(User, InventoryTransaction.actor_id == User.id).where(
        InventoryTransaction.transaction_type.in_(TYPES))
    if q:
        query = query.where(or_(InventoryTransaction.details.icontains(q, autoescape=True),
                               InventoryTransaction.reason.icontains(q, autoescape=True)))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.execute(query.order_by(InventoryTransaction.occurred_at.desc(), InventoryTransaction.id).offset(offset).limit(25))
    return {'total': total, 'items': [{'id': tx.id, 'type': tx.transaction_type, 'at': tx.occurred_at.isoformat(),
             'actor': user.display_name, 'reason': tx.reason, 'details': json.loads(tx.details)} for tx, user in rows]}
