from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.orders import _linked_lps, _order_or_404, _order_view, QA, PRODUCTION_SUPERVISOR
from app.database import get_db
from app.models import (
    Approval,
    ProcessOrder,
    ReviewRevision,
    User,
)
from app.schemas import ReviewDecision
from app.security import allow_roles
from app.services.audit import record_audit
from app.services.inventory import record_inventory_change
from app.services.reporting import create_final_snapshot

router = APIRouter(prefix="/api", tags=["reviews"])


@router.post("/process-orders/{order_id}/review/qa")
def qa_decision(
    order_id: str,
    payload: ReviewDecision,
    db: Session = Depends(get_db),
    user: User = Depends(allow_roles(QA)),
):
    order = _order_or_404(db, order_id, lock=True)
    if order.status != "COMPLETED" or order.review_status != "PENDING_QA":
        raise HTTPException(409, "This process order is not waiting for QA Supervisor review")
    revision = db.scalar(
        select(ReviewRevision)
        .where(ReviewRevision.process_order_id == order.id)
        .order_by(ReviewRevision.revision.desc())
        .with_for_update()
    )
    if not revision or revision.status != "PENDING_QA":
        raise HTTPException(409, "No review revision is pending QA")
    db.add(Approval(revision_id=revision.id, stage="QA_SUPERVISOR", decision=payload.decision,
                    actor_id=user.id, comments=payload.comments))
    if payload.decision == "REJECT":
        revision.status = "REJECTED"
        revision.rejection_reason = payload.comments
        order.review_status = "CORRECTION_REQUIRED"
        action = "QA_REJECTED"
    else:
        revision.status = "PENDING_PRODUCTION"
        order.review_status = "PENDING_PRODUCTION"
        action = "QA_APPROVED"
    order.version += 1
    record_audit(db, actor_id=user.id, entity_type="PROCESS_ORDER", entity_id=order.id,
                 action=action, details={"revision": revision.revision, "comments": payload.comments})
    db.commit()
    return _order_view(db, order)


@router.post("/process-orders/{order_id}/review/production")
def production_decision(
    order_id: str,
    payload: ReviewDecision,
    db: Session = Depends(get_db),
    user: User = Depends(allow_roles(PRODUCTION_SUPERVISOR)),
):
    order = _order_or_404(db, order_id, lock=True)
    if order.status != "COMPLETED" or order.review_status != "PENDING_PRODUCTION":
        raise HTTPException(409, "Production approval is unavailable before QA approval")
    revision = db.scalar(
        select(ReviewRevision)
        .where(ReviewRevision.process_order_id == order.id)
        .order_by(ReviewRevision.revision.desc())
        .with_for_update()
    )
    if not revision or revision.status != "PENDING_PRODUCTION":
        raise HTTPException(409, "No review revision is pending Production Supervisor approval")
    db.add(Approval(revision_id=revision.id, stage="PRODUCTION_SUPERVISOR", decision=payload.decision,
                    actor_id=user.id, comments=payload.comments))
    order.version += 1
    if payload.decision == "REJECT":
        revision.status = "REJECTED"
        revision.rejection_reason = payload.comments
        order.review_status = "CORRECTION_REQUIRED"
        action = "PRODUCTION_REJECTED"
    else:
        revision.status = "APPROVED"
        order.review_status = "APPROVED"
        order.status = "RELEASED"
        order.released_at = datetime.now(UTC)
        lps = _linked_lps(db, order.id, lock=True)
        changes = []
        for lp in lps:
            if lp.status != "QUALITY_HOLD":
                raise HTTPException(409, "All linked LPs must remain on quality hold until release")
            before = (lp.status, lp.location_code, lp.material_id, lp.quantity)
            lp.status = "AVAILABLE"
            lp.version += 1
            changes.append((lp, before[0], before[1], before[2], lp.material_id, before[3], lp.quantity))
        record_inventory_change(db, actor_id=user.id, process_order_id=order.id,
                                transaction_type="QUALITY_RELEASE", reason="Both approvals complete", changes=changes)
        action = "PRODUCTION_APPROVED_AND_RELEASED"
    record_audit(db, actor_id=user.id, entity_type="PROCESS_ORDER", entity_id=order.id,
                 action=action, details={"revision": revision.revision, "comments": payload.comments})
    if order.status == 'RELEASED':
        db.flush()
        create_final_snapshot(db, order, user)
    db.commit()
    return _order_view(db, order)


@router.get("/review-queue")
def review_queue(
    db: Session = Depends(get_db),
    user: User = Depends(allow_roles(QA, PRODUCTION_SUPERVISOR, "QA_OFFICER", "ADMINISTRATOR")),
):
    return [
        _order_view(db, order)
        for order in db.scalars(
            select(ProcessOrder)
            .where(ProcessOrder.active.is_(True), ProcessOrder.status == "COMPLETED", ProcessOrder.review_status.in_([
                "PENDING_QA", "PENDING_PRODUCTION", "CORRECTION_REQUIRED"
            ]))
            .order_by(ProcessOrder.completed_at)
        ).all()
    ]

