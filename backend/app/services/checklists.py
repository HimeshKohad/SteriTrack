import json

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import FormExecution, FormVersion


def resolve_checklist(db: Session, order_id: str) -> FormVersion:
    latest = db.scalar(select(FormExecution).where(FormExecution.process_order_id == order_id)
                       .order_by(FormExecution.revision.desc()).limit(1))
    version = db.get(FormVersion, latest.form_version_id) if latest else db.scalar(
        select(FormVersion).where(FormVersion.published.is_(True), FormVersion.name == 'Sterile Pack Checklist')
        .order_by(FormVersion.version).limit(1))
    if not version:
        raise HTTPException(409, 'No published checklist version is configured')
    return version


def checklist_definition(version: FormVersion) -> dict:
    return {'id': version.id, 'name': version.name, 'version': version.version,
            'fields': json.loads(version.definition_json).get('fields', [])}


def validate_responses(version: FormVersion, responses: dict) -> None:
    for field in checklist_definition(version)['fields']:
        value = responses.get(field['key'])
        if field.get('required') and (value is None or isinstance(value, str) and not value.strip()):
            raise HTTPException(422, f"{field['label']} is required")
        if field['type'] == 'pass_fail' and value not in ('PASS', 'FAIL'):
            raise HTTPException(422, f"{field['label']} must be PASS or FAIL")
        if field['type'] == 'checkbox' and not isinstance(value, bool):
            raise HTTPException(422, f"{field['label']} must be a checkbox value")
