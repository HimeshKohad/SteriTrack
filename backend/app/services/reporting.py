import hashlib
import json
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (Approval, AuditEvent, CycleAttempt, EDHRDocument, FormExecution,
                        FormResponse, FormVersion, Movement, ProcessOrder, ReviewRevision,
                        SterilizationLoad, User, new_id)
from app.services.audit import record_audit


def build_report(db: Session, order: ProcessOrder) -> dict:
    from app.api.orders import _order_view
    view = _order_view(db, order)
    form_history = []
    for execution in db.scalars(
        select(FormExecution)
        .where(FormExecution.process_order_id == order.id)
        .order_by(FormExecution.revision)
    ).all():
        version = db.get(FormVersion, execution.form_version_id)
        submitter = db.get(User, execution.submitted_by) if execution.submitted_by else None
        form_history.append({
            "revision": execution.revision,
            "status": execution.status,
            "version_name": version.name if version else "Unknown form",
            "version_number": version.version if version else None,
            "definition": json.loads(version.definition_json) if version else {},
            "submitted_by": submitter.display_name if submitter else None,
            "submitted_at": execution.submitted_at.isoformat() if execution.submitted_at else None,
            "responses": [
                {"field_key": row.field_key, "value": row.value}
                for row in db.scalars(select(FormResponse).where(FormResponse.execution_id == execution.id)).all()
            ],
        })
    view["form_history"] = form_history
    view["approvals"] = [
        {"stage": a.stage, "decision": a.decision, "comments": a.comments,
         "revision": db.get(ReviewRevision, a.revision_id).revision,
         "actor": db.get(User, a.actor_id).display_name, "decided_at": a.decided_at.isoformat() if a.decided_at else None}
        for a in db.scalars(
            select(Approval)
            .join(ReviewRevision, Approval.revision_id == ReviewRevision.id)
            .where(ReviewRevision.process_order_id == order.id)
            .order_by(Approval.decided_at)
        ).all()
    ]
    view["movement_history"] = [
        {"from": m.from_location, "to": m.to_location, "actor": db.get(User, m.actor_id).display_name,
         "at": m.occurred_at.isoformat() if m.occurred_at else None}
        for m in db.scalars(select(Movement).where(Movement.process_order_id == order.id).order_by(Movement.occurred_at)).all()
    ]
    related_entity_ids = [order.id]
    related_entity_ids.extend(row.id for row in db.scalars(
        select(CycleAttempt)
        .join(SterilizationLoad, CycleAttempt.load_id == SterilizationLoad.id)
        .where(SterilizationLoad.process_order_id == order.id)
    ).all())
    related_entity_ids.extend(row.id for row in db.scalars(select(FormExecution).where(FormExecution.process_order_id == order.id)).all())
    view["audit"] = [
        {"action": event.action, "details": event.details,
         "actor": db.get(User, event.actor_id).display_name,
         "at": event.occurred_at.isoformat() if event.occurred_at else None}
        for event in db.scalars(select(AuditEvent).where(AuditEvent.entity_id.in_(related_entity_ids)).order_by(AuditEvent.occurred_at)).all()
    ]
    view['report_metadata'] = {
        'state': 'RELEASED_UNSAVED' if order.status == 'RELEASED' else 'DRAFT',
        'generated_at': datetime.now(UTC).isoformat(), 'version': 1,
        'report_number': None, 'created_by': None,
    }
    return view



def read_document(document: EDHRDocument) -> dict:
    result = json.loads(document.content_json)
    result['document_integrity'] = {
        'sha256': document.sha256,
        'valid': hashlib.sha256(document.content_json.encode('utf-8')).hexdigest() == document.sha256,
    }
    return result


def create_final_snapshot(db: Session, order: ProcessOrder, actor: User, source='release') -> EDHRDocument:
    existing = db.scalar(select(EDHRDocument).where(EDHRDocument.process_order_id == order.id))
    if existing:
        return existing
    if order.status != 'RELEASED' or order.review_status != 'APPROVED':
        raise HTTPException(409, 'Final eDHR requires a Released process order with both approvals')
    revision = db.scalar(select(ReviewRevision).where(ReviewRevision.process_order_id == order.id)
                         .order_by(ReviewRevision.revision.desc()).limit(1))
    approvals = set(db.scalars(select(Approval.stage).where(Approval.revision_id == revision.id,
                    Approval.decision == 'APPROVE'))) if revision else set()
    if not revision or revision.status != 'APPROVED' or approvals != {'QA_SUPERVISOR', 'PRODUCTION_SUPERVISOR'}:
        raise HTTPException(409, 'The final review revision must contain both approvals')
    document_id = new_id()
    report_number = f'EDHR-{order.order_number}-V1'
    now = datetime.now(UTC)
    record_audit(db, actor_id=actor.id, entity_type='PROCESS_ORDER', entity_id=order.id,
                 action='FINAL_EDHR_SAVED', details={'report_number': report_number, 'document_id': document_id, 'source': source})
    db.flush()
    payload = build_report(db, order)
    payload['report_metadata'] = {
        'state': 'FINAL', 'report_number': report_number, 'version': 1,
        'generated_at': now.isoformat(), 'created_by': actor.display_name,
        'source': source, 'document_id': document_id,
    }
    content = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    document = EDHRDocument(id=document_id, process_order_id=order.id, report_number=report_number,
                            content_json=content, sha256=hashlib.sha256(content.encode('utf-8')).hexdigest(),
                            created_by=actor.id, created_at=now)
    db.add(document)
    db.flush()
    return document
