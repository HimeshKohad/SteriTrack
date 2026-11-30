import json

from sqlalchemy.orm import Session

from app.models import AuditEvent


def record_audit(
    db: Session,
    *,
    actor_id: str,
    entity_type: str,
    entity_id: str,
    action: str,
    details: dict,
) -> None:
    db.add(
        AuditEvent(
            actor_id=actor_id,
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            details=json.dumps(details, sort_keys=True),
        )
    )

