"""Deterministic, additive fictional demo data. Existing BULK records are never reset."""
import argparse
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import insert, select
from sqlalchemy.engine import make_url

from app.database import SessionLocal
from app.models import Base, FormVersion, ProcessOrder, User
from app.settings import settings


def uid(key):
    return str(uuid5(NAMESPACE_URL, f"steritrack/demo/v1/{key}"))


def generate(db, count=2000, locations=1000, material_pairs=500):
    users = {u.username: u.id for u in db.scalars(select(User)).all()}
    if not {'admin', 'operator', 'qa', 'production'} <= users.keys():
        raise RuntimeError('Run python -m app.seed before generating bulk data.')
    form = db.scalar(select(FormVersion).where(FormVersion.name == 'Sterile Pack Checklist', FormVersion.version == 1))
    if not form:
        raise RuntimeError('The baseline checklist is missing.')
    now = datetime.now(UTC).replace(microsecond=0)
    rows = {table.name: [] for table in Base.metadata.sorted_tables}

    def add(table, key, **values):
        record_id = uid(key)
        rows[table].append({'id': record_id, **values})
        return record_id

    def flush():
        for table in Base.metadata.sorted_tables:
            records = rows[table.name]
            if records:
                db.execute(insert(table), records)
                records.clear()
        db.commit()

    # Master records have stable keys and are independently safe to rerun.
    existing = {table.name: set(db.execute(select(table.c.id)).scalars())
                for table in Base.metadata.sorted_tables if table.name in (
                    'locations', 'materials', 'material_transformation_maps')}
    for n in range(locations):
        key = f'location/{n}'
        if uid(key) not in existing['locations']:
            add('locations', key, code=f'BULK-BIN-{n+1:04}', name=f'Demo warehouse {n//100+1:02} / bin {n%100+1:03}', sequence=100+n)
    for n in range(material_pairs):
        for prefix, description in [('NS', 'Non-sterilized'), ('', 'Sterilized')]:
            key = f'material/{prefix}/{n}'
            if uid(key) not in existing['materials']:
                add('materials', key, code=f'{prefix}DEMO{n+1:04}', description=f'{description} syringe assembly variant {n+1:03}', active=True)
        key = f'map/{n}'
        if uid(key) not in existing['material_transformation_maps']:
            add('material_transformation_maps', key, from_material_id=uid(f'material/NS/{n}'), to_material_id=uid(f'material//{n}'), active=True)
    flush()
    existing_lps = set(db.execute(select(Base.metadata.tables['license_plates'].c.id)).scalars())
    reserve_created = 0
    for n in range(locations):
        key = f'reserve-lp/{n}'
        if uid(key) in existing_lps:
            continue
        material = uid(f'material/NS/{n%material_pairs}')
        lot = add('batches', f'reserve-batch/{n}', lot_code=f'BULK-RESERVE-LOT-{n+1:04}', expiry_date=now+timedelta(days=180+n%365))
        lp = add('license_plates', key, lp_number=f'BULK-RESERVE-LP-{n+1:04}', material_id=material, batch_id=lot,
                 quantity=Decimal(500), unit='EA', location_code=f'BULK-BIN-{n+1:04}', status='AVAILABLE', version=1)
        tx = add('inventory_transactions', f'reserve-tx/{n}', transaction_type='OPENING_BALANCE', process_order_id=None,
                 actor_id=users['admin'], reason='Fictional warehouse opening balance', occurred_at=now)
        add('inventory_transaction_lines', f'reserve-line/{n}', transaction_id=tx, lp_id=lp,
            before_status='EMPTY', after_status='AVAILABLE', before_location=f'BULK-BIN-{n+1:04}', after_location=f'BULK-BIN-{n+1:04}',
            before_material_id=material, after_material_id=material, before_quantity=Decimal(0), after_quantity=Decimal(500))
        reserve_created += 1
    flush()
    existing_orders = set(db.scalars(select(ProcessOrder.order_number)))
    created = 0
    for n in range(count):
        number = f'BULK-PROC-{n+1:05}'
        if number in existing_orders:
            continue
        variant = n % 10
        # Assigned; room 1; failed; retry authorized; passed; room 3;
        # pending QA; pending Production; correction; released.
        started = variant > 0
        passed = variant >= 4
        completed = variant >= 6
        released = variant == 9
        room = 'ROOM_1' if variant < 2 else 'ROOM_2' if variant < 5 else 'ROOM_3'
        state = 'RELEASED' if released else 'COMPLETED' if completed else 'IN_PROGRESS' if started else 'ASSIGNED'
        review = {6: 'PENDING_QA', 7: 'PENDING_PRODUCTION', 8: 'CORRECTION_REQUIRED', 9: 'APPROVED'}.get(variant, 'NOT_READY')
        at = now - timedelta(days=(n // 10) % 30, hours=8, minutes=n % 60)
        event_time = at
        order_id = uid(f'order/{n}')
        batch_id = add('batches', f'batch/{n}', lot_code=f'BULK-LOT-{n+1:05}', expiry_date=now+timedelta(days=365+n%365))
        source = uid(f'material/NS/{n%material_pairs}')
        target = uid(f'material//{n%material_pairs}')
        qty = Decimal(100 + (n % 9)*25)
        po_id = add('production_orders', f'production/{n}', order_number=f'BULK-PROD-{n+1:05}', status='COMPLETED', planned_quantity=qty*3, actual_quantity=qty*3)
        add('process_orders', f'order/{n}', order_number=number, status=state, room_code=room, review_status=review,
            cycle_status='PASSED' if passed else 'FAILED' if variant in (2,3) else 'NOT_STARTED',
            created_by=users['admin'], created_at=at, started_by=users['operator'] if started else None,
            started_at=at+timedelta(minutes=10) if started else None, completed_at=at+timedelta(hours=3) if completed else None,
            released_at=at+timedelta(hours=5) if released else None, version=1)
        add('process_order_production_orders', f'po-link/{n}', process_order_id=order_id, production_order_id=po_id)
        lp_ids = [uid(f'lp/{n}/{i}') for i in range(3)]
        for i, lp_id in enumerate(lp_ids):
            lp_state = 'AVAILABLE' if released or not started else 'QUALITY_HOLD' if completed or variant in (2,3) else 'IN_PROCESS'
            add('license_plates', f'lp/{n}/{i}', lp_number=f'BULK-LP-{n+1:05}-{i+1}', material_id=target if passed else source,
                batch_id=batch_id, quantity=qty, unit='EA', location_code=room, status=lp_state, version=1)
            add('process_order_lps', f'lp-link/{n}/{i}', process_order_id=order_id, lp_id=lp_id, linked_at=at)

        def audit(key, action, actor='operator', entity_id=order_id, entity_type='PROCESS_ORDER', **details):
            add('audit_events', f'audit/{n}/{key}', actor_id=users[actor], entity_type=entity_type, entity_id=entity_id,
                action=action, details=json.dumps({'process_order': number, **details}), occurred_at=event_time)

        def ledger(key, before_status, after_status, before_room, after_room, before_mat, after_mat, before_qty=qty):
            tx = add('inventory_transactions', f'tx/{n}/{key}', transaction_type=key, process_order_id=order_id,
                     actor_id=users['production' if key == 'QUALITY_RELEASE' else 'operator'], reason='Fictional demo history', occurred_at=event_time)
            for i, lp_id in enumerate(lp_ids):
                add('inventory_transaction_lines', f'tx-line/{n}/{key}/{i}', transaction_id=tx, lp_id=lp_id,
                    before_status=before_status, after_status=after_status, before_location=before_room, after_location=after_room,
                    before_material_id=before_mat, after_material_id=after_mat, before_quantity=before_qty, after_quantity=qty)

        audit('created', 'CREATED_AND_ASSIGNED', 'admin', lps=3, demo=True)
        ledger('OPENING_BALANCE', 'EMPTY', 'AVAILABLE', 'ROOM_1', 'ROOM_1', source, source, Decimal(0))
        if started:
            event_time = at+timedelta(minutes=10)
            audit('started', 'STARTED')
            ledger('PROCESS_ORDER_START', 'AVAILABLE', 'IN_PROCESS', 'ROOM_1', 'ROOM_1', source, source)
        if variant >= 2:
            event_time = at+timedelta(minutes=20)
            move = add('movements', f'move/{n}/2', process_order_id=order_id, from_location='ROOM_1', to_location='ROOM_2', actor_id=users['operator'], reason='Move to next location', occurred_at=event_time)
            for i, lp_id in enumerate(lp_ids):
                add('movement_lines', f'move-line/{n}/2/{i}', movement_id=move, lp_id=lp_id)
            ledger('MOVE_ROOM_2', 'IN_PROCESS', 'IN_PROCESS', 'ROOM_1', 'ROOM_2', source, source)
            audit('move2', 'GROUP_MOVED', destination='ROOM_2')
            load = add('sterilization_loads', f'load/{n}', process_order_id=order_id, resource_code='STERILIZER-01')
            event_time = at+timedelta(hours=1)
            cycle = add('cycle_attempts', f'cycle/{n}', load_id=load, attempt_number=1, outcome='PASS' if passed else 'FAIL',
                        actor_id=users['operator'], parameters=json.dumps({'mode':'SIMULATED','duration_minutes':48,'profile':'DEMO-CYCLE-A'}), occurred_at=event_time)
            audit('cycle', 'CYCLE_PASS' if passed else 'CYCLE_FAIL', entity_id=cycle, entity_type='STERILIZATION_CYCLE')
            ledger('STERILIZATION_RESULT', 'IN_PROCESS', 'IN_PROCESS' if passed else 'QUALITY_HOLD', 'ROOM_2', 'ROOM_2', source, target if passed else source)
            if variant == 3:
                event_time += timedelta(minutes=10)
                add('cycle_dispositions', f'disposition/{n}', cycle_attempt_id=cycle, actor_id=users['qa'], comments='Demo exception reviewed; retry authorized.', retry_authorized=True, occurred_at=event_time)
                audit('retry', 'RETRY_AUTHORIZED', 'qa', entity_id=cycle, entity_type='STERILIZATION_CYCLE')
            if passed:
                for i, lp_id in enumerate(lp_ids):
                    add('material_transformations', f'transform/{n}/{i}', cycle_attempt_id=cycle, lp_id=lp_id, batch_id=batch_id,
                        from_material_id=source, to_material_id=target, quantity=qty, actor_id=users['operator'], occurred_at=event_time)
        if variant >= 5:
            event_time = at+timedelta(hours=2)
            move = add('movements', f'move/{n}/3', process_order_id=order_id, from_location='ROOM_2', to_location='ROOM_3', actor_id=users['operator'], reason='Move to next location', occurred_at=event_time)
            for i, lp_id in enumerate(lp_ids):
                add('movement_lines', f'move-line/{n}/3/{i}', movement_id=move, lp_id=lp_id)
            ledger('MOVE_ROOM_3', 'IN_PROCESS', 'IN_PROCESS', 'ROOM_2', 'ROOM_3', target, target)
            audit('move3', 'GROUP_MOVED', destination='ROOM_3')
        if completed:
            event_time = at+timedelta(hours=3)
            execution = add('form_executions', f'form/{n}', process_order_id=order_id, form_version_id=form.id, revision=1,
                            status='SUBMITTED', submitted_by=users['operator'], submitted_at=event_time)
            for field, value in {'visual_check':'PASS','packaging_check':'PASS','count_confirmed':'true','operator_note':'Fictional inspection record. Count and packaging verified.'}.items():
                add('form_responses', f'response/{n}/{field}', execution_id=execution, field_key=field, value=value)
            audit('form', 'CHECKLIST_SUBMITTED', entity_id=execution, entity_type='FORM_EXECUTION')
            ledger('QUALITY_HOLD', 'IN_PROCESS', 'QUALITY_HOLD', 'ROOM_3', 'ROOM_3', target, target)
            audit('complete', 'COMPLETED_PENDING_QA')
            revision = add('review_revisions', f'review/{n}', process_order_id=order_id, revision=1,
                           status='REJECTED' if variant==8 else review, rejection_reason='Please clarify the inspection note.' if variant==8 else None,
                           created_by=users['operator'], created_at=event_time)
            if variant >= 7:
                event_time += timedelta(hours=1)
                add('approvals', f'qa/{n}', revision_id=revision, stage='QA_SUPERVISOR', decision='REJECT' if variant==8 else 'APPROVE',
                    actor_id=users['qa'], comments='Please clarify the inspection note.' if variant==8 else 'Demo QA record reviewed.', decided_at=event_time)
                audit('qa', 'QA_REJECTED' if variant==8 else 'QA_APPROVED', 'qa', revision=1)
            if released:
                event_time = at+timedelta(hours=5)
                add('approvals', f'production-approval/{n}', revision_id=revision, stage='PRODUCTION_SUPERVISOR', decision='APPROVE', actor_id=users['production'], comments='Demo production review complete.', decided_at=event_time)
                ledger('QUALITY_RELEASE', 'QUALITY_HOLD', 'AVAILABLE', 'ROOM_3', 'ROOM_3', target, target)
                audit('release', 'PRODUCTION_APPROVED_AND_RELEASED', 'production', revision=1)
        created += 1
        if created % 100 == 0:
            flush()
            print(f'Created {created} process-order scenarios', flush=True)
    flush()
    return {'created_orders': created, 'created_lps': created*3+reserve_created, 'skipped_orders': count-created}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--orders', type=int, default=2000)
    parser.add_argument('--locations', type=int, default=1000)
    parser.add_argument('--material-pairs', type=int, default=500)
    args = parser.parse_args()
    url = make_url(settings.database_url)
    if url.host not in ('localhost', '127.0.0.1', '::1'):
        parser.error('Bulk seed is limited to a local development database.')
    if not 1 <= args.orders <= 10000 or not 1 <= args.locations <= 5000 or not 1 <= args.material_pairs <= 1000:
        parser.error('Use 1-10000 orders, 1-5000 locations, and 1-1000 material pairs.')
    with SessionLocal() as db:
        print(generate(db, args.orders, args.locations, args.material_pairs))


if __name__ == '__main__':
    main()
