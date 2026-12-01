from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    AuditEvent,
    Approval,
    Batch,
    CycleAttempt,
    CycleDisposition,
    FormExecution,
    FormResponse,
    FormVersion,
    LicensePlate,
    Location,
    Material,
    MaterialTransformation,
    MaterialTransformationMap,
    Movement,
    MovementLine,
    ProcessOrder,
    ProcessOrderLP,
    ProcessOrderProductionOrder,
    ProductionOrder,
    ReviewRevision,
    SterilizationLoad,
    User,
)
from app.schemas import CycleRequest, DispositionRequest, FormSubmit, LinkUpdate, ProcessOrderCreate
from app.security import allow_roles
from app.services.audit import record_audit
from app.services.inventory import record_inventory_change
from app.services.eligibility import lp_eligibility
from app.services.checklists import resolve_checklist, checklist_definition, validate_responses

router = APIRouter(prefix="/api", tags=["process orders"])
ADMIN = "ADMINISTRATOR"
OPERATOR = "PRODUCTION_OPERATOR"
QA = "QA_SUPERVISOR"
PRODUCTION_SUPERVISOR = "PRODUCTION_SUPERVISOR"


def _order_or_404(db: Session, order_id: str, *, lock: bool = False) -> ProcessOrder:
    statement = select(ProcessOrder).where(ProcessOrder.id == order_id, ProcessOrder.active.is_(True))
    if lock:
        statement = statement.with_for_update()
    order = db.scalar(statement)
    if not order:
        raise HTTPException(404, "Process order not found")
    return order


def _linked_lps(db: Session, order_id: str, *, lock: bool = False) -> list[LicensePlate]:
    statement = (
        select(LicensePlate)
        .join(ProcessOrderLP, ProcessOrderLP.lp_id == LicensePlate.id)
        .where(ProcessOrderLP.process_order_id == order_id)
        .order_by(LicensePlate.id)
    )
    if lock:
        statement = statement.with_for_update(of=LicensePlate)
    return list(db.scalars(statement).all())


def _linked_production_orders(db: Session, order_id: str) -> list[ProductionOrder]:
    return list(
        db.scalars(
            select(ProductionOrder)
            .join(ProcessOrderProductionOrder, ProcessOrderProductionOrder.production_order_id == ProductionOrder.id)
            .where(ProcessOrderProductionOrder.process_order_id == order_id)
            .order_by(ProductionOrder.order_number)
        ).all()
    )


def _order_view(db: Session, order: ProcessOrder) -> dict:
    lps = _linked_lps(db, order.id)
    production_orders = _linked_production_orders(db, order.id)
    material_by_id = {m.id: m for m in db.scalars(select(Material).where(Material.id.in_({lp.material_id for lp in lps}))).all()}
    batch_by_id = {b.id: b for b in db.scalars(select(Batch).where(Batch.id.in_({lp.batch_id for lp in lps}))).all()}
    form = db.scalar(
        select(FormExecution)
        .where(FormExecution.process_order_id == order.id)
        .order_by(FormExecution.revision.desc())
        .limit(1)
    )
    cycle_rows = list(
        db.scalars(
            select(CycleAttempt)
            .join(SterilizationLoad, CycleAttempt.load_id == SterilizationLoad.id)
            .where(SterilizationLoad.process_order_id == order.id)
            .order_by(CycleAttempt.attempt_number)
        ).all()
    )
    load = db.scalar(select(SterilizationLoad).where(SterilizationLoad.process_order_id == order.id))
    form_version = db.get(FormVersion, form.form_version_id) if form else None
    latest_review = db.scalar(select(ReviewRevision).where(ReviewRevision.process_order_id == order.id)
                              .order_by(ReviewRevision.revision.desc()).limit(1))
    return {
        "id": order.id,
        "order_number": order.order_number,
        "status": order.status,
        "room_code": order.room_code,
        "review_status": order.review_status,
        "cycle_status": order.cycle_status,
        "version": order.version,
        "review_revision": latest_review.revision if latest_review else None,
        "rejection_reason": latest_review.rejection_reason if latest_review else None,
        "completed_at": order.completed_at.isoformat() if order.completed_at else None,
        "released_at": order.released_at.isoformat() if order.released_at else None,
        "production_orders": [
            {"id": po.id, "order_number": po.order_number, "status": po.status,
             "planned_quantity": str(po.planned_quantity), "actual_quantity": str(po.actual_quantity)}
            for po in production_orders
        ],
        "lps": [
            {
                "id": lp.id,
                "lp_number": lp.lp_number,
                "material_code": material_by_id[lp.material_id].code,
                "material_description": material_by_id[lp.material_id].description,
                "batch": batch_by_id[lp.batch_id].lot_code,
                "expiry_date": batch_by_id[lp.batch_id].expiry_date.isoformat() if batch_by_id[lp.batch_id].expiry_date else None,
                "quantity": str(lp.quantity),
                "unit": lp.unit,
                "location_code": lp.location_code,
                "status": lp.status,
            }
            for lp in lps
        ],
        "form": None if not form else {
            "id": form.id,
            "version_id": form.form_version_id,
            "version_name": form_version.name if form_version else None,
            "version_number": form_version.version if form_version else None,
            "revision": form.revision,
            "status": form.status,
            "responses": [
                {"field_key": r.field_key, "value": r.value}
                for r in db.scalars(select(FormResponse).where(FormResponse.execution_id == form.id)).all()
            ],
        },
        "cycle_attempts": [
            {
                "attempt": row.attempt_number,
                "outcome": row.outcome,
                "parameters": row.parameters,
                "resource_code": load.resource_code if load else None,
                "actor": db.get(User, row.actor_id).display_name,
                "occurred_at": row.occurred_at.isoformat() if row.occurred_at else None,
                "disposition": (lambda d: None if not d else {"comments": d.comments, "retry_authorized": d.retry_authorized,
                    "actor": db.get(User, d.actor_id).display_name, "at": d.occurred_at.isoformat()})(
                    db.scalar(select(CycleDisposition).where(CycleDisposition.cycle_attempt_id == row.id))
                ),
            }
            for row in cycle_rows
        ],
        "transformations": [
            {
                "lp_id": transform.lp_id,
                "lp_number": next((lp.lp_number for lp in lps if lp.id == transform.lp_id), transform.lp_id),
                "from_material": db.get(Material, transform.from_material_id).code,
                "to_material": db.get(Material, transform.to_material_id).code,
                "batch": db.get(Batch, transform.batch_id).lot_code,
                "quantity": str(transform.quantity),
                "occurred_at": transform.occurred_at.isoformat() if transform.occurred_at else None,
            }
            for transform in db.scalars(
                select(MaterialTransformation)
                .join(CycleAttempt, MaterialTransformation.cycle_attempt_id == CycleAttempt.id)
                .join(SterilizationLoad, CycleAttempt.load_id == SterilizationLoad.id)
                .where(SterilizationLoad.process_order_id == order.id)
            ).all()
        ],
        "created_at": order.created_at.isoformat() if order.created_at else None,
    }


@router.get("/reference-data")
def reference_data(
    db: Session = Depends(get_db),
    user: User = Depends(allow_roles(ADMIN, OPERATOR, QA, PRODUCTION_SUPERVISOR, "QA_OFFICER")),
    q: str = Query(default='', max_length=80),
    limit: int = Query(default=50, ge=1, le=100),
):
    reference_lps = db.scalars(select(LicensePlate).where(LicensePlate.status != 'ARCHIVED', LicensePlate.lp_number.icontains(q, autoescape=True)).order_by(LicensePlate.lp_number).limit(limit)).all()
    eligibility = lp_eligibility(db, reference_lps)
    return {
        "production_orders": [
            {"id": po.id, "order_number": po.order_number, "status": po.status}
            for po in db.scalars(select(ProductionOrder).where(ProductionOrder.active.is_(True), ProductionOrder.order_number.icontains(q, autoescape=True)).order_by(ProductionOrder.order_number).limit(limit)).all()
        ],
        "lps": [
            {"id": lp.id, "lp_number": lp.lp_number, "material": db.get(Material, lp.material_id).code,
             "status": lp.status, "location": lp.location_code, **eligibility[lp.id]}
            for lp in reference_lps
        ],
        "locations": [
            {"code": loc.code, "name": loc.name, "sequence": loc.sequence}
            for loc in db.scalars(select(Location).where(Location.active.is_(True)).order_by(Location.sequence).limit(limit)).all()
        ],
    }


@router.get("/process-orders")
def list_process_orders(
    db: Session = Depends(get_db),
    user: User = Depends(allow_roles(ADMIN, OPERATOR, QA, PRODUCTION_SUPERVISOR, "QA_OFFICER")),
    q: str = Query(default='', max_length=80),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=25, ge=1, le=50),
    review_status: str = Query(default='', max_length=40),
    completed_only: bool = False,
    lifecycle: Literal['', 'ASSIGNED', 'IN_PROGRESS', 'COMPLETED', 'RELEASED'] = '',
    room: Literal['', 'ROOM_1', 'ROOM_2', 'ROOM_3'] = '',
):
    statement = select(ProcessOrder).where(ProcessOrder.active.is_(True), ProcessOrder.order_number.icontains(q, autoescape=True))
    if review_status:
        statement = statement.where(ProcessOrder.review_status == review_status)
    if completed_only:
        statement = statement.where(ProcessOrder.status.in_(['COMPLETED', 'RELEASED']))
    if lifecycle:
        statement = statement.where(ProcessOrder.status == lifecycle)
    if room:
        statement = statement.where(ProcessOrder.room_code == room)
    total = db.scalar(select(func.count()).select_from(statement.subquery()))
    orders = db.scalars(statement.order_by(ProcessOrder.created_at.desc(), ProcessOrder.order_number).offset(offset).limit(limit)).all()
    counts = dict(db.execute(select(ProcessOrder.status, func.count()).where(ProcessOrder.active.is_(True)).group_by(ProcessOrder.status)).all())
    return {
        'items': [_order_view(db, order) for order in orders], 'total': total,
        'metrics': {'active': counts.get('IN_PROGRESS', 0), 'awaiting_review': counts.get('COMPLETED', 0),
                    'released': counts.get('RELEASED', 0)},
    }


@router.get("/process-orders/{order_id}")
def get_process_order(
    order_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(allow_roles(ADMIN, OPERATOR, QA, PRODUCTION_SUPERVISOR, "QA_OFFICER")),
):
    order = _order_or_404(db, order_id)
    result = _order_view(db, order)
    eligibility = lp_eligibility(db, _linked_lps(db, order.id))
    for lp in result['lps']:
        lp.update(eligibility[lp['id']])
    return result


@router.post("/process-orders", status_code=201)
def create_process_order(
    payload: ProcessOrderCreate,
    db: Session = Depends(get_db),
    user: User = Depends(allow_roles(ADMIN)),
):
    if db.scalar(select(ProcessOrder.id).where(ProcessOrder.order_number == payload.order_number)):
        raise HTTPException(409, "Process order number already exists")
    po_ids = set(payload.production_order_ids)
    lp_ids = set(payload.lp_ids)
    production_orders = list(db.scalars(select(ProductionOrder).where(ProductionOrder.id.in_(po_ids))).all())
    lps = list(db.scalars(select(LicensePlate).where(LicensePlate.id.in_(lp_ids))).all())
    if len(production_orders) != len(po_ids) or len(lps) != len(lp_ids):
        raise HTTPException(422, "One or more selected production orders or LPs do not exist")
    order = ProcessOrder(order_number=payload.order_number, created_by=user.id)
    db.add(order)
    db.flush()
    db.add_all([ProcessOrderProductionOrder(process_order_id=order.id, production_order_id=po.id) for po in production_orders])
    db.add_all([ProcessOrderLP(process_order_id=order.id, lp_id=lp.id) for lp in lps])
    record_audit(db, actor_id=user.id, entity_type="PROCESS_ORDER", entity_id=order.id,
                 action="CREATED_AND_ASSIGNED", details={"production_orders": len(po_ids), "lps": len(lp_ids)})
    db.commit()
    return _order_view(db, order)


@router.put("/process-orders/{order_id}/links")
def update_process_order_links(
    order_id: str,
    payload: LinkUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(allow_roles(ADMIN, OPERATOR)),
):
    order = _order_or_404(db, order_id, lock=True)
    if order.status != "ASSIGNED":
        raise HTTPException(409, "Links are frozen after the process order starts")
    po_ids, lp_ids = set(payload.production_order_ids), set(payload.lp_ids)
    production_orders = list(db.scalars(select(ProductionOrder).where(ProductionOrder.id.in_(po_ids))).all())
    lps = list(db.scalars(select(LicensePlate).where(LicensePlate.id.in_(lp_ids))).all())
    if len(production_orders) != len(po_ids) or len(lps) != len(lp_ids):
        raise HTTPException(422, "One or more selected production orders or LPs do not exist")
    for link in db.scalars(select(ProcessOrderProductionOrder).where(ProcessOrderProductionOrder.process_order_id == order.id)).all():
        db.delete(link)
    for link in db.scalars(select(ProcessOrderLP).where(ProcessOrderLP.process_order_id == order.id)).all():
        db.delete(link)
    db.flush()
    db.add_all([ProcessOrderProductionOrder(process_order_id=order.id, production_order_id=po.id) for po in production_orders])
    db.add_all([ProcessOrderLP(process_order_id=order.id, lp_id=lp.id) for lp in lps])
    order.version += 1
    record_audit(db, actor_id=user.id, entity_type="PROCESS_ORDER", entity_id=order.id,
                 action="ASSIGNMENTS_UPDATED", details={"production_orders": len(po_ids), "lps": len(lp_ids)})
    db.commit()
    return _order_view(db, order)


@router.post("/process-orders/{order_id}/start")
def start_process_order(
    order_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(allow_roles(OPERATOR)),
):
    order = _order_or_404(db, order_id, lock=True)
    if order.status != "ASSIGNED":
        raise HTTPException(409, "Only an Assigned process order can be started")

    lps = _linked_lps(db, order.id, lock=True)
    production_orders = _linked_production_orders(db, order.id)
    if not lps or not production_orders:
        raise HTTPException(409, "The process order needs linked LPs and production orders")
    for lp in lps:
        if lp.parent_mlp_id:
            raise HTTPException(409, f'{lp.lp_number} belongs to an MLP; unpack it before starting the order')
        material = db.get(Material, lp.material_id)
        batch = db.get(Batch, lp.batch_id)
        location = db.scalar(select(Location).where(Location.code == lp.location_code))
        if not material.active or not batch.active or not location.active:
            raise HTTPException(409, f'{lp.lp_number} references archived master data')
        expiry = batch.expiry_date
        if expiry and (expiry.replace(tzinfo=UTC) if expiry.tzinfo is None else expiry) <= datetime.now(UTC):
            raise HTTPException(409, f'{lp.lp_number} belongs to an expired batch')
        if lp.quantity <= 0:
            raise HTTPException(409, f'{lp.lp_number} has no quantity to process')
    materials = {lp.material_id: db.get(Material, lp.material_id) for lp in lps}
    sterile_lps = [f'{lp.lp_number} ({materials[lp.material_id].code})'
                   for lp in lps if not materials[lp.material_id].code.startswith('NS')]
    if sterile_lps:
        raise HTTPException(409, {'message': 'Orders cannot be started with sterilized material; every LP must contain non-sterile NS material',
                                  'lps': sterile_lps})
    mappings = {item.from_material_id: item.to_material_id for item in db.scalars(
        select(MaterialTransformationMap).where(MaterialTransformationMap.active.is_(True))).all()}
    for lp in lps:
        material = materials[lp.material_id]
        target_id = mappings.get(lp.material_id)
        if not target_id:
            raise HTTPException(409, f'{lp.lp_number}: no active sterilization mapping exists for {material.code}; configure it in Master Data before starting')
        target = db.get(Material, target_id)
        if not target or not target.active:
            raise HTTPException(409, f'{lp.lp_number}: destination material {target.code if target else target_id} is unavailable or archived; restore it before starting')
    if any(not po.active for po in production_orders):
        raise HTTPException(409, 'A linked production order is archived')
    resolve_checklist(db, order.id)
    # LP row locks serialize overlapping starts, including starts from different process orders.
    conflicts = db.execute(
        select(ProcessOrder.order_number)
        .join(ProcessOrderLP, ProcessOrderLP.process_order_id == ProcessOrder.id)
        .where(
            ProcessOrderLP.lp_id.in_([lp.id for lp in lps]),
            ProcessOrder.id != order.id,
            ProcessOrder.status.in_(["IN_PROGRESS", "COMPLETED"]),
        )
    ).scalars().all()
    if conflicts:
        raise HTTPException(409, {"message": "One or more LPs are already in a started process order", "conflicting_orders": sorted(set(conflicts))})

    bad_lps = [lp.lp_number for lp in lps if lp.location_code != "ROOM_1" or lp.status != "AVAILABLE"]
    if bad_lps:
        raise HTTPException(409, {"message": "Every LP must be Available in Room 1", "lps": bad_lps})
    incomplete_orders = [po.order_number for po in production_orders if po.status != "COMPLETED"]
    if incomplete_orders:
        raise HTTPException(409, {"message": "All associated production orders must be complete", "orders": incomplete_orders})

    now = datetime.now(UTC)
    changes = []
    for lp in lps:
        before = (lp.status, lp.location_code, lp.material_id, lp.quantity)
        lp.status = "IN_PROCESS"
        lp.version += 1
        changes.append((lp, before[0], before[1], before[2], lp.material_id, before[3], lp.quantity))
    order.status = "IN_PROGRESS"
    order.started_by = user.id
    order.started_at = now
    order.review_status = "NOT_READY"
    order.version += 1
    record_inventory_change(db, actor_id=user.id, process_order_id=order.id,
                            transaction_type="PROCESS_ORDER_START", reason="Start process order", changes=changes)
    record_audit(db, actor_id=user.id, entity_type="PROCESS_ORDER", entity_id=order.id,
                 action="STARTED", details={"lp_count": len(lps), "locked_at": now.isoformat()})
    db.commit()
    return _order_view(db, order)


@router.post("/process-orders/{order_id}/next-location")
def move_to_next_location(
    order_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(allow_roles(OPERATOR)),
):
    order = _order_or_404(db, order_id, lock=True)
    if order.status != "IN_PROGRESS":
        raise HTTPException(409, "Only an In Progress process order can move")
    routes = {"ROOM_1": "ROOM_2", "ROOM_2": "ROOM_3"}
    destination = routes.get(order.room_code)
    if not destination:
        raise HTTPException(409, "There is no next configured room")
    if order.room_code == "ROOM_2" and order.cycle_status != "PASSED":
        raise HTTPException(409, "A passing sterilization cycle is required before moving to Room 3")

    lps = _linked_lps(db, order.id, lock=True)
    if not lps or any(lp.location_code != order.room_code for lp in lps):
        raise HTTPException(409, "Every linked LP must be present in the process order's current room")
    if order.room_code == "ROOM_1" and any(lp.status != "IN_PROCESS" for lp in lps):
        raise HTTPException(409, "Every LP must be In Process before entering Room 2")

    movement = Movement(process_order_id=order.id, from_location=order.room_code,
                        to_location=destination, actor_id=user.id)
    db.add(movement)
    db.flush()
    changes = []
    for lp in lps:
        before = (lp.status, lp.location_code, lp.material_id, lp.quantity)
        lp.location_code = destination
        lp.version += 1
        db.add(MovementLine(movement_id=movement.id, lp_id=lp.id))
        changes.append((lp, before[0], before[1], before[2], lp.material_id, before[3], lp.quantity))
    order.room_code = destination
    order.version += 1
    record_inventory_change(db, actor_id=user.id, process_order_id=order.id,
                            transaction_type="GROUP_MOVEMENT", reason=f"Move group to {destination}", changes=changes)
    record_audit(db, actor_id=user.id, entity_type="PROCESS_ORDER", entity_id=order.id,
                 action="GROUP_MOVED", details={"from": movement.from_location, "to": destination, "lp_count": len(lps)})
    if destination == "ROOM_2" and not db.scalar(select(SterilizationLoad.id).where(SterilizationLoad.process_order_id == order.id)):
        db.add(SterilizationLoad(process_order_id=order.id))
    db.commit()
    return _order_view(db, order)


@router.post("/process-orders/{order_id}/cycle-attempt")
def run_cycle_attempt(
    order_id: str,
    payload: CycleRequest,
    db: Session = Depends(get_db),
    user: User = Depends(allow_roles(OPERATOR)),
):
    order = _order_or_404(db, order_id, lock=True)
    if order.status != "IN_PROGRESS" or order.room_code != "ROOM_2":
        raise HTTPException(409, "A cycle can only run for an In Progress process order in Room 2")
    if order.cycle_status == "PASSED":
        raise HTTPException(409, "A passing cycle is already recorded; move the LP group to Room 3")
    load = db.scalar(select(SterilizationLoad).where(SterilizationLoad.process_order_id == order.id).with_for_update())
    if not load:
        raise HTTPException(409, "Sterilization load is not configured")
    attempts = list(db.scalars(select(CycleAttempt).where(CycleAttempt.load_id == load.id).order_by(CycleAttempt.attempt_number)).all())
    if attempts and attempts[-1].outcome == "FAIL":
        disposition = db.scalar(select(CycleDisposition).where(CycleDisposition.cycle_attempt_id == attempts[-1].id))
        if not disposition or not disposition.retry_authorized:
            raise HTTPException(409, "QA Supervisor disposition is required before another attempt")
    lps = _linked_lps(db, order.id, lock=True)
    if not lps or any(lp.location_code != "ROOM_2" for lp in lps):
        raise HTTPException(409, "The complete LP group must be in Room 2")

    attempt = CycleAttempt(load_id=load.id, attempt_number=len(attempts) + 1, outcome=payload.outcome,
                           parameters='{"profile":"DEMO-CYCLE-A","duration_minutes":48,"mode":"SIMULATED"}', actor_id=user.id)
    db.add(attempt)
    db.flush()
    changes = []
    if payload.outcome == "FAIL":
        for lp in lps:
            before = (lp.status, lp.location_code, lp.material_id, lp.quantity)
            lp.status = "QUALITY_HOLD"
            lp.version += 1
            changes.append((lp, before[0], before[1], before[2], lp.material_id, before[3], lp.quantity))
        order.cycle_status = "FAILED"
    else:
        mapping = {
            item.from_material_id: item.to_material_id
            for item in db.scalars(select(MaterialTransformationMap).where(MaterialTransformationMap.active.is_(True))).all()
        }
        for lp in lps:
            target_id = mapping.get(lp.material_id)
            material = db.get(Material, lp.material_id)
            if not material.code.startswith('NS'):
                raise HTTPException(409, f'{lp.lp_number}: material {material.code} is already sterilized; a cycle requires non-sterile NS material')
            if not target_id:
                raise HTTPException(409, f'{lp.lp_number}: no active sterilization mapping exists for {material.code}')
            target = db.get(Material, target_id)
            if not target or not target.active:
                raise HTTPException(409, f'{lp.lp_number}: destination material {target.code if target else target_id} is archived or unavailable')
        for lp in lps:
            before = (lp.status, lp.location_code, lp.material_id, lp.quantity)
            target_id = mapping[lp.material_id]
            db.add(MaterialTransformation(cycle_attempt_id=attempt.id, lp_id=lp.id, batch_id=lp.batch_id,
                                          from_material_id=lp.material_id, to_material_id=target_id,
                                          quantity=lp.quantity, actor_id=user.id))
            lp.material_id = target_id
            lp.status = "IN_PROCESS"
            lp.version += 1
            changes.append((lp, before[0], before[1], before[2], target_id, before[3], lp.quantity))
        order.cycle_status = "PASSED"
    order.version += 1
    if changes:
        record_inventory_change(db, actor_id=user.id, process_order_id=order.id,
                                transaction_type="STERILIZATION_RESULT", reason=f"Simulated cycle {payload.outcome}", changes=changes)
    record_audit(db, actor_id=user.id, entity_type="STERILIZATION_CYCLE", entity_id=attempt.id,
                 action=f"CYCLE_{payload.outcome}", details={"process_order": order.order_number, "attempt": attempt.attempt_number})
    db.commit()
    return _order_view(db, order)


@router.post("/process-orders/{order_id}/cycle-disposition")
def record_cycle_disposition(
    order_id: str,
    payload: DispositionRequest,
    db: Session = Depends(get_db),
    user: User = Depends(allow_roles(QA)),
):
    order = _order_or_404(db, order_id, lock=True)
    if order.status != "IN_PROGRESS" or order.room_code != "ROOM_2" or order.cycle_status != "FAILED":
        raise HTTPException(409, "QA disposition is only available after a failed cycle in Room 2")
    load = db.scalar(select(SterilizationLoad).where(SterilizationLoad.process_order_id == order.id))
    attempt = db.scalar(select(CycleAttempt).where(CycleAttempt.load_id == load.id).order_by(CycleAttempt.attempt_number.desc()))
    if not attempt or attempt.outcome != "FAIL":
        raise HTTPException(409, "No failed cycle is awaiting disposition")
    prior = db.scalar(select(CycleDisposition).where(CycleDisposition.cycle_attempt_id == attempt.id))
    if prior:
        raise HTTPException(409, "This failed attempt already has a disposition")
    db.add(CycleDisposition(cycle_attempt_id=attempt.id, actor_id=user.id,
                            comments=payload.comments, retry_authorized=True))
    order.version += 1
    record_audit(db, actor_id=user.id, entity_type="STERILIZATION_CYCLE", entity_id=attempt.id,
                 action="RETRY_AUTHORIZED", details={"comments": payload.comments})
    db.commit()
    return {"ok": True, "message": "Retry authorized. A Production Operator may start another attempt."}


@router.post("/process-orders/{order_id}/submit-checklist")
def submit_checklist(
    order_id: str,
    payload: FormSubmit,
    db: Session = Depends(get_db),
    user: User = Depends(allow_roles(OPERATOR)),
):
    order = _order_or_404(db, order_id, lock=True)
    if order.status == "IN_PROGRESS" and order.room_code != "ROOM_3":
        raise HTTPException(409, "The checklist is completed in Room 3")
    correction = order.status == "COMPLETED" and order.review_status == "CORRECTION_REQUIRED"
    if not (order.status == "IN_PROGRESS" and order.room_code == "ROOM_3") and not correction:
        raise HTTPException(409, "Checklist submission is not available in this order state")
    latest = db.scalar(select(FormExecution).where(FormExecution.process_order_id == order.id)
                       .order_by(FormExecution.revision.desc()).limit(1))
    if latest and not correction:
        previous_responses = {
            row.field_key: row.value
            for row in db.scalars(select(FormResponse).where(FormResponse.execution_id == latest.id)).all()
        }
        if (previous_responses.get("visual_check") == "PASS"
                and previous_responses.get("packaging_check") == "PASS"
                and previous_responses.get("count_confirmed") == "true"):
            raise HTTPException(409, "The required checklist is already submitted")
    form_version = resolve_checklist(db, order.id)
    validate_responses(form_version, payload.model_dump())
    execution = FormExecution(process_order_id=order.id, form_version_id=form_version.id,
                              revision=1 if not latest else latest.revision + 1, status="SUBMITTED", submitted_by=user.id,
                              submitted_at=datetime.now(UTC))
    db.add(execution)
    db.flush()
    db.add_all([
        FormResponse(execution_id=execution.id, field_key="visual_check", value=payload.visual_check),
        FormResponse(execution_id=execution.id, field_key="packaging_check", value=payload.packaging_check),
        FormResponse(execution_id=execution.id, field_key="count_confirmed", value=str(payload.count_confirmed).lower()),
        FormResponse(execution_id=execution.id, field_key="operator_note", value=payload.operator_note),
    ])
    correction_passed = (
        payload.visual_check == "PASS"
        and payload.packaging_check == "PASS"
        and payload.count_confirmed
    )
    if correction and correction_passed:
        latest_review = db.scalar(select(ReviewRevision).where(ReviewRevision.process_order_id == order.id)
                                  .order_by(ReviewRevision.revision.desc()).limit(1))
        revision = latest_review.revision + 1
        db.add(ReviewRevision(process_order_id=order.id, revision=revision, status="PENDING_QA", created_by=user.id))
        order.review_status = "PENDING_QA"
    order.version += 1
    record_audit(db, actor_id=user.id, entity_type="FORM_EXECUTION", entity_id=execution.id,
                 action="CHECKLIST_SUBMITTED", details={"process_order": order.order_number, "revision": execution.revision})
    db.commit()
    return _order_view(db, order)


@router.post("/process-orders/{order_id}/complete")
def complete_process_order(
    order_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(allow_roles(OPERATOR)),
):
    order = _order_or_404(db, order_id, lock=True)
    if order.status != "IN_PROGRESS" or order.room_code != "ROOM_3":
        raise HTTPException(409, "Order must be In Progress in Room 3 to complete")
    if order.cycle_status != 'PASSED':
        raise HTTPException(409, 'A passing sterilization cycle is required before completion')
    form = db.scalar(select(FormExecution).where(FormExecution.process_order_id == order.id)
                     .order_by(FormExecution.revision.desc()).limit(1))
    if not form or form.status != "SUBMITTED":
        raise HTTPException(409, "Submit the required checklist before completing the order")
    responses = {
        row.field_key: row.value
        for row in db.scalars(select(FormResponse).where(FormResponse.execution_id == form.id)).all()
    }
    if responses.get("visual_check") != "PASS" or responses.get("packaging_check") != "PASS" or responses.get("count_confirmed") != "true":
        raise HTTPException(409, "All checklist checks must pass before completing the order")
    lps = _linked_lps(db, order.id, lock=True)
    if not lps or any(lp.status != "IN_PROCESS" or lp.location_code != "ROOM_3" for lp in lps):
        raise HTTPException(409, "All LPs must be in Room 3 and In Process")
    changes = []
    for lp in lps:
        before = (lp.status, lp.location_code, lp.material_id, lp.quantity)
        lp.status = "QUALITY_HOLD"
        lp.version += 1
        changes.append((lp, before[0], before[1], before[2], lp.material_id, before[3], lp.quantity))
    order.status = "COMPLETED"
    order.review_status = "PENDING_QA"
    order.completed_at = datetime.now(UTC)
    order.version += 1
    revision = db.scalar(select(ReviewRevision).where(ReviewRevision.process_order_id == order.id)
                         .order_by(ReviewRevision.revision.desc()).limit(1))
    if not revision:
        db.add(ReviewRevision(process_order_id=order.id, revision=1, status="PENDING_QA", created_by=user.id))
    record_inventory_change(db, actor_id=user.id, process_order_id=order.id,
                            transaction_type="QUALITY_HOLD", reason="Process order completed pending approval", changes=changes)
    record_audit(db, actor_id=user.id, entity_type="PROCESS_ORDER", entity_id=order.id,
                 action="COMPLETED_PENDING_QA", details={"lp_count": len(lps)})
    db.commit()
    return _order_view(db, order)


@router.get('/process-orders/{order_id}/checklist')
def get_checklist(
    order_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(allow_roles(ADMIN, OPERATOR, QA, PRODUCTION_SUPERVISOR, 'QA_OFFICER')),
):
    _order_or_404(db, order_id)
    return checklist_definition(resolve_checklist(db, order_id))


@router.get("/process-orders/{order_id}/edhr")
def edhr(
    order_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(allow_roles(ADMIN, OPERATOR, QA, PRODUCTION_SUPERVISOR, "QA_OFFICER")),
):
    order = _order_or_404(db, order_id)
    from app.models import EDHRDocument
    from app.services.reporting import build_report, read_document
    document = db.scalar(select(EDHRDocument).where(EDHRDocument.process_order_id == order.id))
    return read_document(document) if document else build_report(db, order)


@router.post('/process-orders/{order_id}/edhr/snapshot')
def save_final_edhr(order_id: str, db: Session = Depends(get_db),
                    user: User = Depends(allow_roles(ADMIN, PRODUCTION_SUPERVISOR))):
    from app.services.reporting import create_final_snapshot, read_document
    order = _order_or_404(db, order_id, lock=True)
    document = create_final_snapshot(db, order, user, source='saved_after_release')
    db.commit()
    return read_document(document)


@router.get('/process-orders/{order_id}/edhr/download')
def download_edhr(order_id: str, db: Session = Depends(get_db),
                  user: User = Depends(allow_roles(ADMIN, OPERATOR, QA, PRODUCTION_SUPERVISOR, 'QA_OFFICER'))):
    import re
    from fastapi.responses import Response
    from app.models import EDHRDocument
    from app.services.reporting import read_document
    _order_or_404(db, order_id)
    document = db.scalar(select(EDHRDocument).where(EDHRDocument.process_order_id == order_id))
    if not document:
        raise HTTPException(409, 'Save a final snapshot before downloading the record')
    if not read_document(document)['document_integrity']['valid']:
        raise HTTPException(409, 'Stored document integrity check failed')
    filename = re.sub(r'[^a-zA-Z0-9_.-]', '_', document.report_number) + '.json'
    return Response(document.content_json.encode('utf-8'), media_type='application/json',
                    headers={'Content-Disposition': f'attachment; filename="{filename}"',
                             'X-Content-SHA256': document.sha256})


@router.get('/process-orders/{order_id}/edhr/pdf')
def download_edhr_pdf(order_id: str, db: Session = Depends(get_db),
                      user: User = Depends(allow_roles(ADMIN, OPERATOR, QA, PRODUCTION_SUPERVISOR, 'QA_OFFICER'))):
    import re
    from fastapi.responses import Response
    from app.models import EDHRDocument
    from app.services.reporting import read_document
    from app.services.pdf_report import render_final_pdf
    _order_or_404(db, order_id)
    document = db.scalar(select(EDHRDocument).where(EDHRDocument.process_order_id == order_id))
    if not document:
        raise HTTPException(409, 'Save a final snapshot before downloading a PDF')
    report = read_document(document)
    if not report['document_integrity']['valid']:
        raise HTTPException(409, 'Stored document integrity check failed')
    filename = re.sub(r'[^a-zA-Z0-9_.-]', '_', document.report_number) + '.pdf'
    return Response(render_final_pdf(report), media_type='application/pdf',
                    headers={'Content-Disposition': f'attachment; filename="{filename}"',
                             'X-Source-JSON-SHA256': document.sha256})
