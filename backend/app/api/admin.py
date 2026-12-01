from datetime import UTC, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (AuditEvent, Batch, LicensePlate, Location, Material, MaterialTransformationMap,
                       ProcessOrder, ProcessOrderLP, ProcessOrderProductionOrder, ProductionOrder, User, MasterLicensePlate)
from app.security import allow_roles
from app.services.audit import record_audit
from app.services.inventory import record_inventory_change

router = APIRouter(prefix='/api/admin', tags=['admin data management'])
admin_user = allow_roles('ADMINISTRATOR')
master_reader = allow_roles('ADMINISTRATOR', 'PRODUCTION_OPERATOR', 'QA_SUPERVISOR', 'PRODUCTION_SUPERVISOR', 'QA_OFFICER')
MODELS = {'materials': Material, 'batches': Batch, 'locations': Location, 'production-orders': ProductionOrder,
          'mlps': MasterLicensePlate, 'lps': LicensePlate, 'process-orders': ProcessOrder, 'material-mappings': MaterialTransformationMap}


class Change(BaseModel):
    values: dict = Field(default_factory=dict)
    reason: str = Field(min_length=5, max_length=500)

    @field_validator('reason')
    @classmethod
    def meaningful_reason(cls, value):
        if len(value.strip()) < 5:
            raise ValueError('Enter a reason of at least five non-space characters')
        return value.strip()


class StrictValues(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class MaterialValues(StrictValues):
    code: str = Field(min_length=2, max_length=60)
    description: str = Field(min_length=2, max_length=200)


class BatchValues(StrictValues):
    lot_code: str = Field(min_length=2, max_length=80)
    expiry_date: datetime | None = None

    @field_validator('expiry_date')
    @classmethod
    def utc_date(cls, value):
        return value.replace(tzinfo=UTC) if value and value.tzinfo is None else value


class LocationValues(StrictValues):
    code: str = Field(min_length=2, max_length=50)
    name: str = Field(min_length=2, max_length=100)


class ProductionValues(StrictValues):
    order_number: str = Field(min_length=3, max_length=50)
    planned_quantity: Decimal = Field(gt=0, max_digits=14, decimal_places=3)
    actual_quantity: Decimal = Field(ge=0, max_digits=14, decimal_places=3)
    status: str = Field(pattern='^(PLANNED|IN_PROGRESS|COMPLETED)$')


class ProcessValues(StrictValues):
    order_number: str = Field(min_length=3, max_length=50)


class LPValues(StrictValues):
    lp_number: str = Field(min_length=2, max_length=60)
    material_code: str = Field(min_length=2, max_length=60)
    lot_code: str = Field(min_length=2, max_length=80)
    location_code: str = Field(min_length=2, max_length=50)
    quantity: Decimal = Field(ge=0, max_digits=14, decimal_places=3)
    unit: str = Field(pattern='^EA$')


class MLPValues(StrictValues):
    mlp_number: str = Field(min_length=2, max_length=60)
    location_code: str = Field(min_length=2, max_length=50)


class MappingValues(StrictValues):
    from_material: str = Field(min_length=2, max_length=60)
    to_material: str = Field(min_length=2, max_length=60)


SCHEMAS = {'materials': MaterialValues, 'batches': BatchValues, 'locations': LocationValues,
           'production-orders': ProductionValues, 'process-orders': ProcessValues,
           'mlps': MLPValues, 'lps': LPValues, 'material-mappings': MappingValues}
IDENTIFIERS = {'materials': 'code', 'batches': 'lot_code', 'locations': 'code',
               'production-orders': 'order_number', 'process-orders': 'order_number', 'mlps': 'mlp_number', 'lps': 'lp_number'}


def model_for(resource):
    if resource not in MODELS:
        raise HTTPException(404, 'Unknown admin resource')
    return MODELS[resource]


def serialize(record, db):
    result = {column.name: getattr(record, column.name) for column in record.__table__.columns}
    if isinstance(record, LicensePlate):
        result.update(material_code=db.get(Material, record.material_id).code,
                      lot_code=db.get(Batch, record.batch_id).lot_code, active=record.status != 'ARCHIVED')
    if isinstance(record, MasterLicensePlate):
        members = list(db.scalars(select(LicensePlate).where(LicensePlate.parent_mlp_id == record.id).order_by(LicensePlate.lp_number)))
        result.update(quantity=str(sum((lp.quantity for lp in members), Decimal(0))), unit='EA', member_count=len(members),
                      members=[{'lp_number': lp.lp_number, 'quantity': str(lp.quantity), 'unit': lp.unit} for lp in members])
    if isinstance(record, MaterialTransformationMap):
        result.update(from_material=db.get(Material, record.from_material_id).code,
                      to_material=db.get(Material, record.to_material_id).code)
    return {key: str(value) if isinstance(value, Decimal) else value.isoformat() if isinstance(value, datetime) else value
            for key, value in result.items()}


def active_reference(db, model, column, value, label):
    record = db.scalar(select(model).where(column == value))
    if not record or not record.active:
        raise HTTPException(422, f'{label} does not exist or is archived')
    return record


def started_lp_order(db, lp_id):
    return db.scalar(select(ProcessOrder.order_number).join(ProcessOrderLP, ProcessOrderLP.process_order_id == ProcessOrder.id)
        .where(ProcessOrderLP.lp_id == lp_id, ProcessOrder.status != 'ASSIGNED').limit(1))


def orders_needing_materials(db, source_ids):
    return sorted(set(db.scalars(select(ProcessOrder.order_number).join(
        ProcessOrderLP, ProcessOrderLP.process_order_id == ProcessOrder.id).join(
        LicensePlate, LicensePlate.id == ProcessOrderLP.lp_id).where(
        LicensePlate.material_id.in_(source_ids), ProcessOrder.active.is_(True),
        ProcessOrder.status.in_(['ASSIGNED', 'IN_PROGRESS', 'COMPLETED']))).all()))


def commit(db):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'A record with this identifier or mapping already exists, or a reference is invalid')


@router.get('/{resource}')
def list_records(resource: str, q: str = Query(default='', max_length=80), offset: int = Query(default=0, ge=0),
                 limit: int = Query(default=25, ge=1, le=100), include_archived: bool = False,
                 db: Session = Depends(get_db), user: User = Depends(master_reader)):
    model = model_for(resource)
    statement = select(model)
    if not include_archived:
        statement = statement.where(model.status != 'ARCHIVED' if model is LicensePlate else model.active.is_(True))
    fields = [column for column in model.__table__.columns if column.name in
              ('code', 'name', 'description', 'order_number', 'lp_number', 'mlp_number', 'lot_code')]
    if q and fields:
        statement = statement.where(or_(*[column.icontains(q, autoescape=True) for column in fields]))
    elif q and model is MaterialTransformationMap:
        matching_materials = select(Material.id).where(or_(Material.code.icontains(q, autoescape=True),
                                                          Material.description.icontains(q, autoescape=True)))
        statement = statement.where(or_(MaterialTransformationMap.from_material_id.in_(matching_materials),
                                       MaterialTransformationMap.to_material_id.in_(matching_materials)))
    total = db.scalar(select(func.count()).select_from(statement.subquery()))
    order_column = getattr(model, IDENTIFIERS.get(resource, 'id'))
    records = db.scalars(statement.order_by(order_column, model.id).offset(offset).limit(limit)).all()
    return {'items': [serialize(record, db) for record in records], 'total': total}


@router.get('/{resource}/{record_id}/history')
def record_history(resource: str, record_id: str, db: Session = Depends(get_db), user: User = Depends(master_reader)):
    model = model_for(resource)
    if not db.get(model, record_id):
        raise HTTPException(404, 'Record not found')
    events = db.execute(select(AuditEvent, User).join(User, AuditEvent.actor_id == User.id)
        .where(AuditEvent.entity_id == record_id).order_by(AuditEvent.occurred_at.desc(), AuditEvent.id).limit(100)).all()
    import json
    return [{'id': event.id, 'action': event.action, 'actor': actor.display_name,
             'at': event.occurred_at.isoformat(), 'details': json.loads(event.details)} for event, actor in events]


@router.post('/{resource}', status_code=201)
def create_record(resource: str, change: Change, db: Session = Depends(get_db), user: User = Depends(admin_user)):
    model = model_for(resource)
    try:
        values = SCHEMAS[resource].model_validate(change.values).model_dump()
    except ValidationError as exc:
        raise HTTPException(422, exc.errors(include_context=False))
    if model is ProcessOrder:
        values['created_by'] = user.id
    if model is LicensePlate:
        material = active_reference(db, Material, Material.code, values.pop('material_code'), 'Material')
        batch = active_reference(db, Batch, Batch.lot_code, values.pop('lot_code'), 'Batch')
        active_reference(db, Location, Location.code, values['location_code'], 'Location')
        values.update(material_id=material.id, batch_id=batch.id, status='AVAILABLE')
    if model is MasterLicensePlate:
        active_reference(db, Location, Location.code, values['location_code'], 'Location')
    if model is MaterialTransformationMap:
        source = active_reference(db, Material, Material.code, values.pop('from_material'), 'Source material')
        target = active_reference(db, Material, Material.code, values.pop('to_material'), 'Target material')
        if source.id == target.id:
            raise HTTPException(422, 'Source and target materials must be different')
        if db.scalar(select(MaterialTransformationMap.id).where(MaterialTransformationMap.from_material_id == source.id)):
            raise HTTPException(409, 'Source material already has a mapping; edit or restore that record')
        values.update(from_material_id=source.id, to_material_id=target.id)
    record = model(**values)
    db.add(record)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'This identifier already exists')
    if model is LicensePlate:
        record_inventory_change(db, actor_id=user.id, process_order_id=None, transaction_type='ADMIN_LP_RECEIPT', reason=change.reason,
            changes=[(record, 'EMPTY', record.location_code, record.material_id, record.material_id, Decimal(0), record.quantity)])
    record_audit(db, actor_id=user.id, entity_type=resource.upper(), entity_id=record.id, action='ADMIN_CREATED',
                 details={'reason': change.reason, 'after': serialize(record, db)})
    commit(db)
    return serialize(record, db)


@router.put('/{resource}/{record_id}')
def edit_record(resource: str, record_id: str, change: Change, db: Session = Depends(get_db), user: User = Depends(admin_user)):
    model = model_for(resource)
    record = db.scalar(select(model).where(model.id == record_id).with_for_update())
    if not record:
        raise HTTPException(404, 'Record not found')
    before = serialize(record, db)
    if not before.get('active', True):
        raise HTTPException(409, 'Restore this record before editing it')
    if model is LicensePlate:
        raise HTTPException(409, 'Use Adjust stock for LP changes; material and batch cannot be silently edited')
    if model is MaterialTransformationMap:
        raise HTTPException(409, 'Material mappings are immutable; archive and create a different source mapping')
    try:
        values = SCHEMAS[resource].model_validate(change.values).model_dump()
    except ValidationError as exc:
        raise HTTPException(422, exc.errors(include_context=False))
    if model is MasterLicensePlate:
        active_reference(db, Location, Location.code, values['location_code'], 'Location')
        if db.scalar(select(LicensePlate.id).where(LicensePlate.parent_mlp_id == record.id).limit(1)):
            raise HTTPException(409, 'Use Move MLP in Transactions to relocate a nonempty container')
        record.version += 1
    identifier = IDENTIFIERS[resource]
    if values[identifier] != getattr(record, identifier):
        raise HTTPException(409, 'Business identifiers cannot be renamed; create a new record')
    if model is ProcessOrder and record.status != 'ASSIGNED':
        raise HTTPException(409, 'Started process orders are frozen')
    if model is ProductionOrder and db.scalar(select(ProcessOrder.id).join(ProcessOrderProductionOrder,
        ProcessOrderProductionOrder.process_order_id == ProcessOrder.id).where(
        ProcessOrderProductionOrder.production_order_id == record.id, ProcessOrder.status != 'ASSIGNED').limit(1)):
        raise HTTPException(409, 'Production order is linked to a started process order and cannot be changed')
    if model is Batch and db.scalar(select(ProcessOrder.id).join(ProcessOrderLP, ProcessOrderLP.process_order_id == ProcessOrder.id)
        .join(LicensePlate, LicensePlate.id == ProcessOrderLP.lp_id).where(LicensePlate.batch_id == record.id,
        ProcessOrder.status != 'ASSIGNED').limit(1)):
        raise HTTPException(409, 'Batch is referenced by started manufacturing records and cannot be changed')
    for key, value in values.items():
        setattr(record, key, value)
    record_audit(db, actor_id=user.id, entity_type=resource.upper(), entity_id=record.id,
        action='ADMIN_EDITED', details={'reason': change.reason, 'before': before, 'after': serialize(record, db)})
    commit(db)
    return serialize(record, db)


@router.post('/{resource}/{record_id}/archive')
def archive_record(resource: str, record_id: str, change: Change, db: Session = Depends(get_db), user: User = Depends(admin_user)):
    model = model_for(resource)
    record = db.scalar(select(model).where(model.id == record_id).with_for_update())
    if not record:
        raise HTTPException(404, 'Record not found')
    before = serialize(record, db)
    if not before['active']:
        raise HTTPException(409, 'Record is already archived')
    if model is MaterialTransformationMap:
        dependencies = orders_needing_materials(db, [record.from_material_id])
        if dependencies:
            raise HTTPException(409, {'message': 'This material transformation is required by active process orders', 'orders': dependencies})
    if model is Material:
        source_ids = list(db.scalars(select(MaterialTransformationMap.from_material_id).where(
            MaterialTransformationMap.to_material_id == record.id, MaterialTransformationMap.active.is_(True))))
        dependencies = orders_needing_materials(db, source_ids) if source_ids else []
        if dependencies:
            raise HTTPException(409, {'message': f'Destination material {record.code} is required by active process orders', 'orders': dependencies})
    if model is Location and record.code in ('ROOM_1', 'ROOM_2', 'ROOM_3'):
        raise HTTPException(409, 'The three configured process rooms cannot be archived')
    if model is ProcessOrder and record.status != 'ASSIGNED':
        raise HTTPException(409, 'Only Assigned process orders may be archived')
    if model is MasterLicensePlate and db.scalar(select(LicensePlate.id).where(LicensePlate.parent_mlp_id == record.id).limit(1)):
        raise HTTPException(409, 'Unpack all LPs before archiving an MLP')
    if model is Location and db.scalar(select(MasterLicensePlate.id).where(MasterLicensePlate.location_code == record.code, MasterLicensePlate.active.is_(True)).limit(1)):
        raise HTTPException(409, 'Location contains active MLPs')
    if model in (Material, Batch, Location):
        column, value = (LicensePlate.material_id, record.id) if model is Material else (LicensePlate.batch_id, record.id) if model is Batch else (LicensePlate.location_code, record.code)
        if db.scalar(select(LicensePlate.id).where(column == value, LicensePlate.status != 'ARCHIVED').limit(1)):
            raise HTTPException(409, 'Referenced by non-archived LPs; archive or relocate eligible stock first')
    if model is ProductionOrder and db.scalar(select(ProcessOrder.id).join(ProcessOrderProductionOrder,
        ProcessOrderProductionOrder.process_order_id == ProcessOrder.id).where(
        ProcessOrderProductionOrder.production_order_id == record.id, ProcessOrder.active.is_(True)).limit(1)):
        raise HTTPException(409, 'Unlink this production order from active process orders first')
    if model is LicensePlate:
        if record.quantity != 0 or record.parent_mlp_id or started_lp_order(db, record.id):
            raise HTTPException(409, 'Only empty LPs without started manufacturing history may be archived')
        record.status = 'ARCHIVED'
        record.version += 1
        record_inventory_change(db, actor_id=user.id, process_order_id=None, transaction_type='ADMIN_LP_ARCHIVE', reason=change.reason,
            changes=[(record, before['status'], record.location_code, record.material_id, record.material_id, record.quantity, record.quantity)])
    else:
        record.active = False
        if model is ProcessOrder:
            record.version += 1
    record_audit(db, actor_id=user.id, entity_type=resource.upper(), entity_id=record.id, action='ADMIN_ARCHIVED',
                 details={'reason': change.reason, 'before': before, 'after': serialize(record, db)})
    commit(db)
    return serialize(record, db)


@router.post('/{resource}/{record_id}/restore')
def restore_record(resource: str, record_id: str, change: Change, db: Session = Depends(get_db), user: User = Depends(admin_user)):
    model = model_for(resource)
    record = db.scalar(select(model).where(model.id == record_id).with_for_update())
    if not record:
        raise HTTPException(404, 'Record not found')
    if serialize(record, db)['active']:
        raise HTTPException(409, 'Record is already active')
    if model is LicensePlate:
        active_reference(db, Material, Material.id, record.material_id, 'Material')
        active_reference(db, Batch, Batch.id, record.batch_id, 'Batch')
        active_reference(db, Location, Location.code, record.location_code, 'Location')
        record.status = 'AVAILABLE'
        record.version += 1
        record_inventory_change(db, actor_id=user.id, process_order_id=None, transaction_type='ADMIN_LP_RESTORE', reason=change.reason,
            changes=[(record, 'ARCHIVED', record.location_code, record.material_id, record.material_id, record.quantity, record.quantity)])
    else:
        if model is MaterialTransformationMap:
            active_reference(db, Material, Material.id, record.from_material_id, 'Source material')
            active_reference(db, Material, Material.id, record.to_material_id, 'Destination material')
        if model is MasterLicensePlate:
            active_reference(db, Location, Location.code, record.location_code, 'Location')
        record.active = True
        if model is ProcessOrder:
            record.version += 1
    record_audit(db, actor_id=user.id, entity_type=resource.upper(), entity_id=record.id, action='ADMIN_RESTORED', details={'reason': change.reason})
    commit(db)
    return serialize(record, db)


class StockAdjustment(BaseModel):
    quantity: Decimal = Field(ge=0, max_digits=14, decimal_places=3)
    location_code: str = Field(min_length=2, max_length=50)
    expected_version: int
    reason: str = Field(min_length=5, max_length=500)

    @field_validator('reason')
    @classmethod
    def meaningful_reason(cls, value):
        if len(value.strip()) < 5:
            raise ValueError('Enter a reason of at least five non-space characters')
        return value.strip()


@router.post('/lps/{record_id}/adjust')
def adjust_stock(record_id: str, change: StockAdjustment, db: Session = Depends(get_db), user: User = Depends(admin_user)):
    lp = db.scalar(select(LicensePlate).where(LicensePlate.id == record_id).with_for_update())
    if not lp:
        raise HTTPException(404, 'LP not found')
    if lp.version != change.expected_version:
        raise HTTPException(409, 'LP has changed; refresh before adjusting')
    if lp.status != 'AVAILABLE' or lp.parent_mlp_id or started_lp_order(db, lp.id):
        raise HTTPException(409, 'Only Available LPs without started manufacturing history may be adjusted')
    active_reference(db, Location, Location.code, change.location_code, 'Location')
    before = serialize(lp, db)
    old_qty, old_location = lp.quantity, lp.location_code
    lp.quantity, lp.location_code = change.quantity, change.location_code
    lp.version += 1
    record_inventory_change(db, actor_id=user.id, process_order_id=None, transaction_type='ADMIN_STOCK_ADJUSTMENT', reason=change.reason,
        changes=[(lp, before['status'], old_location, lp.material_id, lp.material_id, old_qty, lp.quantity)])
    record_audit(db, actor_id=user.id, entity_type='LICENSE_PLATE', entity_id=lp.id, action='ADMIN_STOCK_ADJUSTED',
        details={'reason': change.reason, 'before': before, 'after': serialize(lp, db)})
    commit(db)
    return serialize(lp, db)
