"""Read-only eligibility hints. Start still rechecks all rules under LP row locks."""
from datetime import UTC, datetime
from sqlalchemy import select
from app.models import Batch, Location, Material, MaterialTransformationMap, ProcessOrder, ProcessOrderLP


def lp_eligibility(db, lps):
    if not lps:
        return {}
    materials = {m.id: m for m in db.scalars(select(Material).where(Material.id.in_({lp.material_id for lp in lps})))}
    batches = {b.id: b for b in db.scalars(select(Batch).where(Batch.id.in_({lp.batch_id for lp in lps})))}
    locations = {l.code: l for l in db.scalars(select(Location).where(Location.code.in_({lp.location_code for lp in lps})))}
    mappings = {m.from_material_id: m.to_material_id for m in db.scalars(select(MaterialTransformationMap).where(
        MaterialTransformationMap.from_material_id.in_(materials), MaterialTransformationMap.active.is_(True)))}
    targets = {m.id: m for m in db.scalars(select(Material).where(Material.id.in_(set(mappings.values()))))}
    reservations = {}
    for lp_id, number in db.execute(select(ProcessOrderLP.lp_id, ProcessOrder.order_number).join(
        ProcessOrder, ProcessOrder.id == ProcessOrderLP.process_order_id).where(
        ProcessOrderLP.lp_id.in_([lp.id for lp in lps]), ProcessOrder.status.in_(['IN_PROGRESS', 'COMPLETED']))):
        reservations.setdefault(lp_id, []).append(number)
    now = datetime.now(UTC)
    result = {}
    for lp in lps:
        material, batch, location = materials[lp.material_id], batches[lp.batch_id], locations[lp.location_code]
        reserved = sorted(set(reservations.get(lp.id, [])))
        reasons = []
        if reserved:
            reasons.append('Reserved by ' + ', '.join(reserved))
        if lp.status != 'AVAILABLE': reasons.append('Stock status: ' + lp.status.replace('_', ' ').lower())
        if lp.location_code != 'ROOM_1': reasons.append('Must be in Room 1')
        if lp.parent_mlp_id: reasons.append('Unpack from MLP before start')
        if lp.quantity <= 0: reasons.append('No quantity available')
        if not material.active: reasons.append('Source material is archived')
        if not batch.active: reasons.append('Batch is archived')
        if not location.active: reasons.append('Location is archived')
        expiry = batch.expiry_date
        if expiry and (expiry.replace(tzinfo=UTC) if expiry.tzinfo is None else expiry) <= now: reasons.append('Batch has expired')
        if not material.code.startswith('NS'):
            reasons.append('Already sterilized material: ' + material.code)
        elif material.id not in mappings:
            reasons.append('No active sterilization mapping')
        elif not targets[mappings[material.id]].active:
            reasons.append('Destination material ' + targets[mappings[material.id]].code + ' is archived')
        result[lp.id] = {'reserved_by': reserved, 'start_eligible': not reasons, 'start_blockers': reasons}
    return result
