import unittest
from decimal import Decimal

from sqlalchemy import func, select

from tests import test_http
from app.models import InventoryTransaction, InventoryTransactionLine, LicensePlate


class TransactionTests(unittest.TestCase):
    setUp = test_http.HttpTests.setUp
    tearDown = test_http.HttpTests.tearDown
    request = test_http.HttpTests.request
    login = test_http.HttpTests.login

    def transaction(self, operation, expected=200, **values):
        status, body = self.request('POST', '/api/transactions', {'operation': operation, 'reason': 'Inventory regression check', **values})
        self.assertEqual(status, expected, body)
        return body

    def create(self, resource, values):
        status, body = self.request('POST', '/api/admin/' + resource, {'values': values, 'reason': 'Transaction test setup'})
        self.assertEqual(status, 201, body)
        return body

    def test_split_merge_preserves_balance_genealogy_and_ledger(self):
        self.login('operator', 'SteriOperator!2026')
        result = self.transaction('SPLIT_LP', source_lp='LP-10001', new_lp='SPLIT-CHILD', quantity='75')
        self.assertEqual(len(result['balances']), 2)
        self.transaction('SPLIT_LP', expected=409, source_lp='LP-10001', new_lp='OVERDRAW', quantity='200')
        self.transaction('SPLIT_LP', expected=409, source_lp='LP-10001', new_lp='SPLIT-CHILD', quantity='5')
        self.transaction('MERGE_LP', source_lp='SPLIT-CHILD', destination='LP-10001', destination_type='LP')
        self.transaction('MERGE_LP', expected=409, source_lp='SPLIT-CHILD', destination='LP-10001')
        with self.factory() as db:
            parent = db.scalar(select(LicensePlate).where(LicensePlate.lp_number == 'LP-10001'))
            child = db.scalar(select(LicensePlate).where(LicensePlate.lp_number == 'SPLIT-CHILD'))
            self.assertEqual(parent.quantity, Decimal('250'))
            self.assertEqual(child.quantity, Decimal(0))
            self.assertEqual(child.status, 'DEPLETED')
            self.assertEqual((parent.batch_id, parent.material_id, parent.location_code, parent.unit),
                             (child.batch_id, child.material_id, child.location_code, child.unit))
            self.assertEqual(db.scalar(select(func.sum(LicensePlate.quantity))), Decimal('450'))
            self.assertEqual(db.scalar(select(func.count()).select_from(InventoryTransaction)), 2)
            self.assertEqual(db.scalar(select(func.count()).select_from(InventoryTransactionLine)), 4)
        self.assertEqual(self.request('GET', '/api/transactions')[1]['total'], 2)

    def test_mlp_group_move_unpack_totals_and_guards(self):
        self.login('admin', 'SteriAdmin!2026')
        mlp = self.create('mlps', {'mlp_number': 'MASTER-1', 'location_code': 'ROOM_1'})
        warehouse = self.create('locations', {'code': 'WARE-A', 'name': 'Warehouse A'})
        self.transaction('MERGE_LP', source_lp='LP-10001', destination_type='MLP', destination='MASTER-1')
        self.transaction('MERGE_LP', source_lp='LP-10002', destination_type='MLP', destination='MASTER-1')
        container = self.request('GET', '/api/admin/mlps')[1]['items'][0]
        self.assertEqual(container['member_count'], 2)
        self.assertEqual(Decimal(container['quantity']), Decimal('450'))
        self.assertEqual(self.request('POST', '/api/admin/mlps/' + mlp['id'] + '/archive', {'reason': 'Cannot archive nonempty group'})[0], 409)
        self.assertEqual(self.request('POST', '/api/admin/locations/' + warehouse['id'] + '/archive', {'reason': 'Archive empty location'})[0], 200)
        self.transaction('MOVE_MLP', expected=404, source_mlp='MASTER-1', destination_location='WARE-A')
        self.request('POST', '/api/admin/locations/' + warehouse['id'] + '/restore', {'reason': 'Restore destination location'})
        self.transaction('MOVE_LP', expected=409, source_lp='LP-10001', destination_location='WARE-A')
        self.login('operator', 'SteriOperator!2026')
        self.assertEqual(self.request('POST', '/api/process-orders/' + self.order_id + '/start')[0], 409)
        self.transaction('MOVE_MLP', source_mlp='MASTER-1', destination_location='WARE-A')
        with self.factory() as db:
            self.assertEqual(set(db.scalars(select(LicensePlate.location_code))), {'WARE-A'})
            self.assertEqual(db.scalar(select(func.sum(LicensePlate.quantity))), Decimal('450'))
        self.transaction('UNPACK_LP', source_lp='LP-10001')
        self.assertEqual(Decimal(self.request('GET', '/api/admin/mlps')[1]['items'][0]['quantity']), Decimal('200'))
        self.transaction('UNPACK_LP', expected=409, source_lp='LP-10001')
        self.transaction('MOVE_LP', source_lp='LP-10001', destination_location='ROOM_1')

    def test_missing_invalid_and_incompatible_records_leave_stock_unchanged(self):
        self.login('admin', 'SteriAdmin!2026')
        self.transaction('MOVE_LP', expected=422, source_lp='', destination_location='ROOM_1')
        self.transaction('MERGE_LP', expected=422, source_lp='LP-10001', destination='')
        self.transaction('MOVE_LP', expected=404, source_lp='UNKNOWN', destination_location='ROOM_1')
        self.transaction('MOVE_LP', expected=404, source_lp='LP-10001', destination_location='UNKNOWN')
        self.transaction('MOVE_LP', expected=409, source_lp='LP-10001', destination_location='ROOM_1')
        self.transaction('MERGE_LP', expected=422, source_lp='LP-10001', destination='LP-10001')
        self.transaction('MERGE_LP', expected=404, source_lp='LP-10001', destination_type='MLP', destination='MISSING')
        self.transaction('SPLIT_LP', expected=422, source_lp='LP-10001', new_lp='BAD-QTY', quantity='-1')
        self.transaction('SPLIT_LP', expected=422, source_lp='LP-10001', new_lp='BAD-QTY', quantity='0.0001')
        self.create('lps', {'lp_number': 'DIFFERENT', 'material_code': 'CBRS350', 'lot_code': 'LOT-CBRS-26001',
                            'location_code': 'ROOM_1', 'quantity': '10', 'unit': 'EA'})
        self.transaction('MERGE_LP', expected=409, source_lp='LP-10001', destination='DIFFERENT')
        with self.factory() as db:
            self.assertEqual(db.scalar(select(LicensePlate.quantity).where(LicensePlate.lp_number == 'LP-10001')), Decimal('250'))
            self.assertEqual(db.scalar(select(func.count()).select_from(InventoryTransaction).where(InventoryTransaction.transaction_type.in_(['LP_MOVE', 'LP_MERGE', 'LP_SPLIT']))), 0)

    def test_role_csrf_and_started_order_protection(self):
        self.assertEqual(self.request('POST', '/api/transactions', {'operation': 'MOVE_LP', 'reason': 'Check unauthorized mutation'})[0], 401)
        self.login('qa-viewer', 'SteriView!2026')
        self.assertEqual(self.request('GET', '/api/admin/materials')[0], 200)
        self.transaction('MOVE_LP', expected=403, source_lp='LP-10001', destination_location='ROOM_3')
        self.assertEqual(self.request('POST', '/api/admin/mlps', {'values': {'mlp_number': 'DENIED', 'location_code': 'ROOM_1'}, 'reason': 'No master data permission'})[0], 403)
        self.login('operator', 'SteriOperator!2026')
        self.assertEqual(self.request('POST', '/api/transactions', {'operation': 'MOVE_LP', 'source_lp': 'LP-10001', 'destination_location': 'ROOM_3', 'reason': 'Missing CSRF test'}, csrf=False)[0], 403)
        self.assertEqual(self.request('POST', '/api/process-orders/' + self.order_id + '/start')[0], 200)
        self.transaction('MOVE_LP', expected=409, source_lp='LP-10001', destination_location='ROOM_3')
        self.transaction('SPLIT_LP', expected=409, source_lp='LP-10001', new_lp='BLOCKED', quantity='10')
        self.transaction('MERGE_LP', expected=409, source_lp='LP-10001', destination='LP-10002')

    def test_empty_destination_receives_stock_and_overflow_is_rejected(self):
        self.login('admin', 'SteriAdmin!2026')
        common = {'material_code': 'NSCBRS350', 'lot_code': 'LOT-CBRS-26001', 'location_code': 'ROOM_1', 'unit': 'EA'}
        self.create('lps', common | {'lp_number': 'EMPTY-DEST', 'quantity': '0'})
        self.transaction('MERGE_LP', source_lp='LP-10001', destination='EMPTY-DEST')
        self.create('lps', common | {'lp_number': 'MAX-DEST', 'quantity': '99999999999.999'})
        self.transaction('MERGE_LP', expected=409, source_lp='LP-10002', destination='MAX-DEST')
        with self.factory() as db:
            self.assertEqual(db.scalar(select(LicensePlate.quantity).where(LicensePlate.lp_number == 'EMPTY-DEST')), Decimal(250))
            self.assertEqual(db.scalar(select(LicensePlate.quantity).where(LicensePlate.lp_number == 'LP-10002')), Decimal(200))
