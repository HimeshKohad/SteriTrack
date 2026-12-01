"""Exercise the real ASGI/HTTP boundary without a network port or extra client dependency."""
import asyncio
import json
import os
import unittest
from datetime import UTC, datetime, timedelta
from http.cookies import SimpleCookie
from unittest.mock import patch

os.environ.setdefault('DATABASE_URL', 'sqlite://')

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import seed
from app.database import get_db
from app.main import app
from app.models import Base, ProcessOrder, UserSession, Material, MaterialTransformationMap, CycleAttempt, LicensePlate


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread': False})
        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(self.engine, autoflush=False, expire_on_commit=False)
        with patch.object(seed, 'SessionLocal', self.factory):
            seed.seed()
        def database_override():
            with self.factory() as db:
                yield db
        app.dependency_overrides[get_db] = database_override
        self.cookies = {}
        with self.factory() as db:
            self.order_id = db.scalar(select(ProcessOrder.id).where(ProcessOrder.order_number == 'PROC-26001'))

    def tearDown(self):
        app.dependency_overrides.clear()
        self.engine.dispose()

    def request(self, method, path, body=None, csrf=True):
        async def run():
            data = json.dumps(body).encode() if body is not None else b''
            headers = [(b'content-type', b'application/json'), (b'host', b'localhost')]
            if self.cookies:
                headers.append((b'cookie', '; '.join(f'{key}={value}' for key, value in self.cookies.items()).encode()))
            if csrf and self.cookies.get('steritrack_csrf'):
                headers.append((b'x-csrf-token', self.cookies['steritrack_csrf'].encode()))
            sent = []
            received = False
            async def receive():
                nonlocal received
                if not received:
                    received = True
                    return {'type': 'http.request', 'body': data, 'more_body': False}
                await asyncio.sleep(60)
                return {'type': 'http.disconnect'}
            async def send(message):
                sent.append(message)
            await app({'type': 'http', 'asgi': {'version': '3.0'}, 'http_version': '1.1',
                       'method': method, 'scheme': 'http', 'path': path, 'raw_path': path.encode(),
                       'query_string': b'', 'headers': headers, 'server': ('localhost', 80),
                       'client': ('127.0.0.1', 12345), 'root_path': ''}, receive, send)
            response = next(message for message in sent if message['type'] == 'http.response.start')
            raw = b''.join(message.get('body', b'') for message in sent if message['type'] == 'http.response.body')
            self.last_body = raw
            self.last_headers = response['headers']
            for key, value in response['headers']:
                if key == b'set-cookie':
                    cookie = SimpleCookie(value.decode())
                    for name, item in cookie.items():
                        if item['max-age'] == '0': self.cookies.pop(name, None)
                        else: self.cookies[name] = item.value
            content_type = next((value.decode() for key, value in response['headers'] if key == b'content-type'), '')
            return response['status'], json.loads(raw) if raw and 'application/json' in content_type else raw if raw else None
        return asyncio.run(run())

    def login(self, username, password):
        status, body = self.request('POST', '/api/auth/login', {'username': username, 'password': password})
        self.assertEqual(status, 200, body)
        return body

    def test_operator_can_reassign_lps_only_before_start(self):
        self.login('operator', 'SteriOperator!2026')
        base = f'/api/process-orders/{self.order_id}'
        status, order = self.request('GET', base)
        self.assertEqual(status, 200)
        original = {'lp_ids': [lp['id'] for lp in order['lps']],
                    'production_order_ids': [po['id'] for po in order['production_orders']]}
        reduced = {**original, 'lp_ids': original['lp_ids'][:1]}
        self.assertEqual(self.request('PUT', base + '/links', reduced, csrf=False)[0], 403)
        status, updated = self.request('PUT', base + '/links', reduced)
        self.assertEqual(status, 200, updated)
        self.assertEqual([lp['id'] for lp in updated['lps']], reduced['lp_ids'])
        status, restored = self.request('PUT', base + '/links', original)
        self.assertEqual(status, 200, restored)
        self.assertEqual({lp['id'] for lp in restored['lps']}, set(original['lp_ids']))
        self.assertEqual(self.request('POST', base + '/start')[0], 200)
        status, error = self.request('PUT', base + '/links', reduced)
        self.assertEqual(status, 409)
        self.assertIn('frozen', error['detail'])
        self.login('qa-viewer', 'SteriView!2026')
        self.assertEqual(self.request('PUT', base + '/links', original)[0], 403)
        self.login('admin', 'SteriAdmin!2026')
        self.assertEqual(self.request('PUT', base + '/links', original)[0], 409)

    def test_reference_eligibility_reports_live_reservations_and_sterile_stock(self):
        self.login('operator', 'SteriOperator!2026')
        lps = self.request('GET', '/api/reference-data')[1]['lps']
        self.assertTrue(all(lp['start_eligible'] and not lp['reserved_by'] for lp in lps))
        self.assertEqual(self.request('POST', f'/api/process-orders/{self.order_id}/start')[0], 200)
        lps = self.request('GET', '/api/reference-data')[1]['lps']
        self.assertTrue(all(lp['reserved_by'] == ['PROC-26001'] and not lp['start_eligible'] for lp in lps))
        with self.factory() as db:
            from app.models import LicensePlate
            plate = db.scalar(select(LicensePlate))
            plate.material_id = db.scalar(select(Material.id).where(Material.code == 'CBRS350'))
            db.commit()
        lps = self.request('GET', '/api/reference-data')[1]['lps']
        self.assertTrue(any(any('Already sterilized' in reason for reason in lp['start_blockers']) for lp in lps))

    def test_active_order_dependencies_block_mapping_and_destination_archive(self):
        self.login('admin', 'SteriAdmin!2026')
        with self.factory() as db:
            mapping = db.scalar(select(MaterialTransformationMap))
            mapping_id, destination_id = mapping.id, mapping.to_material_id
        reason = {'reason': 'Verify active order dependency protection'}
        for path in [f'/api/admin/material-mappings/{mapping_id}/archive', f'/api/admin/materials/{destination_id}/archive']:
            status, error = self.request('POST', path, reason)
            self.assertEqual(status, 409, error)
            self.assertIn('PROC-26001', error['detail']['orders'])
        # Mapping search matches either material's code, not an internal UUID.
        from app.api.admin import list_records
        with self.factory() as db:
            from app.models import User
            admin = db.scalar(select(User).where(User.username == 'admin'))
            matches = list_records('material-mappings', q='CBRS350', offset=0, limit=25, include_archived=False, db=db, user=admin)
            self.assertEqual(matches['total'], 1)
            for order in db.scalars(select(ProcessOrder)):
                order.active = False
            db.commit()
        self.assertEqual(self.request('POST', f'/api/admin/material-mappings/{mapping_id}/archive', reason)[0], 200)

    def test_cycle_error_identifies_archived_destination_without_partial_changes(self):
        self.login('operator', 'SteriOperator!2026')
        base = f'/api/process-orders/{self.order_id}'
        self.assertEqual(self.request('POST', base + '/start')[0], 200)
        self.assertEqual(self.request('POST', base + '/next-location')[0], 200)
        # Simulate legacy inconsistent configuration; the Admin UI now prevents this archive.
        with self.factory() as db:
            db.scalar(select(Material).where(Material.code == 'CBRS350')).active = False
            db.commit()
        status, error = self.request('POST', base + '/cycle-attempt', {'outcome': 'PASS'})
        self.assertEqual(status, 409)
        self.assertIn('destination material CBRS350 is archived', error['detail'])
        with self.factory() as db:
            self.assertFalse(db.scalars(select(CycleAttempt)).all())
            self.assertTrue(all(lp.status == 'IN_PROCESS' for lp in db.scalars(select(LicensePlate))))

    def test_session_csrf_roles_logout_and_expiry(self):
        self.assertEqual(self.request('GET', '/api/process-orders')[0], 401)
        self.assertEqual(self.request('POST', '/api/auth/login', {'username': 'operator', 'password': 'wrong'})[0], 401)
        self.login('qa-viewer', 'SteriView!2026')
        cookie_headers = [value.decode().lower() for key, value in self.last_headers if key == b'set-cookie']
        self.assertTrue(any('steritrack_session=' in value and 'httponly' in value and 'samesite=lax' in value for value in cookie_headers))
        self.assertEqual(self.request('GET', '/api/auth/me')[0], 200)
        self.assertEqual(self.request('POST', f'/api/process-orders/{self.order_id}/start')[0], 403)
        self.login('operator', 'SteriOperator!2026')
        self.assertEqual(self.request('POST', f'/api/process-orders/{self.order_id}/start', csrf=False)[0], 403)
        self.assertEqual(self.request('POST', f'/api/process-orders/{self.order_id}/start')[0], 200)
        stolen_cookie = dict(self.cookies)
        self.assertEqual(self.request('POST', '/api/auth/logout')[0], 204)
        self.cookies = stolen_cookie
        self.assertEqual(self.request('GET', '/api/auth/me')[0], 401)
        self.login('operator', 'SteriOperator!2026')
        from app.security import _digest
        with self.factory() as db:
            session = db.scalar(select(UserSession).where(UserSession.token_hash == _digest(self.cookies['steritrack_session'])))
            session.expires_at = datetime.now(UTC) - timedelta(minutes=1)
            db.commit()
        self.assertEqual(self.request('GET', '/api/auth/me')[0], 401)

    def test_http_manufacturing_journey_and_validation(self):
        self.login('operator', 'SteriOperator!2026')
        base = f'/api/process-orders/{self.order_id}'
        for action in ('start', 'next-location'):
            self.assertEqual(self.request('POST', f'{base}/{action}')[0], 200)
        self.assertEqual(self.request('POST', f'{base}/cycle-attempt', {'outcome': 'PASS'})[0], 200)
        self.assertEqual(self.request('POST', f'{base}/next-location')[0], 200)
        status, definition = self.request('GET', f'{base}/checklist')
        self.assertEqual(status, 200)
        self.assertEqual(len(definition['fields']), 4)
        self.assertEqual(self.request('POST', f'{base}/submit-checklist', {})[0], 422)
        payload = {'visual_check': 'PASS', 'packaging_check': 'PASS', 'count_confirmed': True, 'operator_note': 'Counts and packaging inspected.'}
        self.assertEqual(self.request('POST', f'{base}/submit-checklist', payload)[0], 200)
        self.assertEqual(self.request('POST', f'{base}/complete')[0], 200)
        self.assertEqual(self.request('POST', f'{base}/review/qa', {'decision': 'APPROVE', 'comments': 'Reviewed.'})[0], 403)
        self.login('production', 'SteriProd!2026')
        self.assertEqual(self.request('POST', f'{base}/review/production', {'decision': 'APPROVE', 'comments': 'Reviewed.'})[0], 409)
        self.login('qa', 'SteriQA!2026')
        self.assertEqual(self.request('POST', f'{base}/review/qa', {'decision': 'APPROVE', 'comments': 'Reviewed.'})[0], 200)
        self.login('production', 'SteriProd!2026')
        status, result = self.request('POST', f'{base}/review/production', {'decision': 'APPROVE', 'comments': 'Reviewed.'})
        self.assertEqual(status, 200)
        self.assertEqual(result['status'], 'RELEASED')
        status, report = self.request('GET', f'{base}/edhr')
        self.assertEqual(status, 200)
        self.assertEqual(len(report['approvals']), 2)
        self.assertEqual(report['form_history'][0]['version_number'], 1)
        self.assertEqual(report['report_metadata']['state'], 'FINAL')
        self.assertTrue(report['document_integrity']['valid'])
        status, download = self.request('GET', f'{base}/edhr/download')
        self.assertEqual(status, 200)
        import hashlib
        self.assertEqual(hashlib.sha256(self.last_body).hexdigest(), report['document_integrity']['sha256'])
        self.assertEqual(download['report_metadata']['document_id'], report['report_metadata']['document_id'])
        pdf_status, pdf = self.request('GET', f'{base}/edhr/pdf')
        self.assertEqual(pdf_status, 200)
        self.assertTrue(pdf.startswith(b'%PDF-'))
        self.assertTrue(any(key == b'x-source-json-sha256' and value.decode() == report['document_integrity']['sha256'] for key, value in self.last_headers))
        # Repeated saves return the original document; they cannot overwrite it.
        status, repeated = self.request('POST', f'{base}/edhr/snapshot')
        self.assertEqual(status, 200)
        self.assertEqual(repeated, report)
        self.assertEqual(self.request('GET', '/api/inventory')[0], 200)
        self.login('admin', 'SteriAdmin!2026')
        with self.factory() as db:
            material = db.scalar(select(Material).where(Material.code == 'CBRS350'))
            material_id = material.id
        status, updated = self.request('PUT', '/api/admin/materials/'+material_id,
            {'values': {'code': 'CBRS350', 'description': 'Changed master description after release'}, 'reason': 'Verify saved eDHR isolation'})
        self.assertEqual(status, 200)
        self.assertEqual(self.request('GET', f'{base}/edhr')[1], report)
        self.assertEqual(self.request('GET', f'{base}/edhr/pdf')[1], pdf)
        self.assertEqual(self.request('POST', '/api/admin/process-orders/'+self.order_id+'/archive', {'reason': 'Attempt to archive released order'})[0], 409)
        lp_id = result['lps'][0]['id']
        self.assertEqual(self.request('POST', '/api/admin/lps/'+lp_id+'/adjust', {'quantity': '0', 'location_code': 'ROOM_3', 'expected_version': 1, 'reason': 'Attempt to change released stock'})[0], 409)

    def test_admin_creation_adjustment_archiving_and_access(self):
        self.login('operator', 'SteriOperator!2026')
        self.assertEqual(self.request('POST', f'/api/process-orders/{self.order_id}/edhr/snapshot')[0], 403)
        self.assertEqual(self.request('GET', '/api/admin/materials')[0], 200)
        self.assertEqual(self.request('POST', '/api/admin/materials', {'values': {'code': 'TEST', 'description': 'Test'}, 'reason': 'Demo setup'})[0], 403)
        self.login('admin', 'SteriAdmin!2026')
        self.assertEqual(self.request('POST', f'/api/process-orders/{self.order_id}/edhr/snapshot')[0], 409)
        def create(resource, values):
            status, row = self.request('POST', '/api/admin/'+resource, {'values': values, 'reason': 'Create fictional demo records'})
            self.assertEqual(status, 201, row)
            return row
        material = create('materials', {'code': 'ADMIN-TEST', 'description': 'Admin test assembly'})
        batch = create('batches', {'lot_code': 'ADMIN-LOT', 'expiry_date': '2030-01-01T00:00:00Z'})
        create('locations', {'code': 'ADMIN-BIN', 'name': 'Admin warehouse bin'})
        lp = create('lps', {'lp_number': 'ADMIN-LP', 'material_code': 'ADMIN-TEST', 'lot_code': 'ADMIN-LOT', 'location_code': 'ADMIN-BIN', 'quantity': '100', 'unit': 'EA'})
        self.assertEqual(self.request('POST', '/api/admin/materials', {'values': {'code': 'ADMIN-TEST', 'description': 'Duplicate'}, 'reason': 'Duplicate test'})[0], 409)
        change = {'values': {'code': 'ADMIN-TEST', 'description': 'Updated description'}, 'reason': 'Clarify material description'}
        self.assertEqual(self.request('PUT', '/api/admin/materials/'+material['id'], change)[0], 200)
        self.assertEqual(self.request('POST', '/api/admin/materials/'+material['id']+'/archive', {'reason': 'Archive test'})[0], 409)
        room = next(item for item in self.request('GET', '/api/admin/locations')[1]['items'] if item['code'] == 'ROOM_1')
        self.assertEqual(self.request('POST', '/api/admin/locations/'+room['id']+'/archive', {'reason': 'Try archive'})[0], 409)
        adjustment = {'quantity': '0', 'location_code': 'ADMIN-BIN', 'expected_version': lp['version'], 'reason': 'Correct demo opening stock'}
        status, adjusted = self.request('POST', '/api/admin/lps/'+lp['id']+'/adjust', adjustment)
        self.assertEqual(status, 200, adjusted)
        self.assertEqual(self.request('POST', '/api/admin/lps/'+lp['id']+'/adjust', adjustment)[0], 409)
        self.assertEqual(self.request('POST', '/api/admin/lps/'+lp['id']+'/archive', {'reason': 'Remove empty handling unit'})[0], 200)
        self.assertEqual(self.request('POST', '/api/admin/materials/'+material['id']+'/archive', {'reason': 'Remove inactive material'})[0], 200)
        self.assertEqual(self.request('POST', '/api/admin/lps/'+lp['id']+'/restore', {'reason': 'Restore LP for demo'})[0], 422)
        self.assertEqual(self.request('POST', '/api/admin/materials/'+material['id']+'/restore', {'reason': 'Restore material for demo'})[0], 200)
        self.assertEqual(self.request('POST', '/api/admin/lps/'+lp['id']+'/restore', {'reason': 'Restore LP for demo'})[0], 200)
        status, history = self.request('GET', '/api/admin/lps/'+lp['id']+'/history')
        self.assertEqual(status, 200)
        self.assertIn('ADMIN_STOCK_ADJUSTED', [event['action'] for event in history])
        self.assertTrue(all(event['details'].get('reason') for event in history))
        ledger = self.request('GET', '/api/inventory/'+lp['id'])[1]['ledger']
        self.assertEqual(len(ledger), 4)
        order = create('process-orders', {'order_number': 'ADMIN-PROC'})
        self.assertEqual(self.request('POST', '/api/admin/process-orders/'+order['id']+'/archive', {'reason': 'Remove unstarted order'})[0], 200)
        self.assertEqual(self.request('GET', '/api/process-orders/'+order['id'])[0], 404)
