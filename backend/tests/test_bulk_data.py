from sqlalchemy import func, select

from app.models import Batch, LicensePlate, Location, ProcessOrder, ProductionOrder
from app.seed_bulk import generate
import test_workflow


class BulkDataTests(test_workflow.WorkflowTests):
    # Reuse the isolated fixture without rerunning its journey tests in this class.
    test_failure_retry_correction_and_sequential_release = None
    test_role_dependency_rejects_wrong_role = None
    test_start_requires_published_form = None
    test_release_rolls_back_if_snapshot_creation_fails = None

    def test_bulk_data_is_linked_and_rerunnable(self):
        result = generate(self.db, count=10, locations=12, material_pairs=3)
        self.assertEqual(result['created_orders'], 10)
        self.assertEqual(self.db.scalar(select(func.count()).select_from(LicensePlate)), 44)
        self.assertEqual(self.db.scalar(select(func.count()).select_from(Location)), 15)
        counts = {model.__tablename__: self.db.scalar(select(func.count()).select_from(model))
                  for model in (ProcessOrder, LicensePlate, Batch, Location, ProductionOrder)}
        again = generate(self.db, count=10, locations=12, material_pairs=3)
        self.assertEqual(again['created_orders'], 0)
        for model in (ProcessOrder, LicensePlate, Batch, Location, ProductionOrder):
            self.assertEqual(self.db.scalar(select(func.count()).select_from(model)), counts[model.__tablename__])
        released = self.db.scalar(select(ProcessOrder).where(ProcessOrder.order_number == 'BULK-PROC-00010'))
        from app.api.orders import edhr, list_process_orders
        report = edhr(released.id, self.db, self.qa)
        self.assertEqual(report['status'], 'RELEASED')
        self.assertEqual(len(report['approvals']), 2)
        self.assertEqual(len(report['transformations']), 3)
        self.assertEqual(len(report['movement_history']), 2)
        page = list_process_orders(self.db, self.qa, q='BULK', offset=0, limit=3, review_status='', completed_only=False)
        self.assertEqual(page['total'], 10)
        self.assertEqual(len(page['items']), 3)
        filtered = list_process_orders(self.db, self.qa, q='BULK', offset=0, limit=3, review_status='APPROVED', completed_only=True)
        self.assertEqual(filtered['total'], 1)
        assigned = list_process_orders(self.db, self.qa, q='BULK', offset=0, limit=25, review_status='',
            completed_only=False, lifecycle='ASSIGNED', room='ROOM_1')
        self.assertEqual(assigned['total'], 1)
        self.assertTrue(all(order['status'] == 'ASSIGNED' and order['room_code'] == 'ROOM_1' for order in assigned['items']))
        incompatible = list_process_orders(self.db, self.qa, q='BULK', offset=0, limit=25, review_status='',
            completed_only=True, lifecycle='ASSIGNED', room='ROOM_1')
        self.assertEqual(incompatible['total'], 0)
        from app.api.inventory import inventory_detail, inventory_list
        stock = inventory_list(q='BULK-RESERVE', stock_status='AVAILABLE', offset=0, limit=5, db=self.db, user=self.qa)
        self.assertEqual(stock['total'], 12)
        self.assertEqual(len(stock['items']), 5)
        self.assertEqual(stock['quantities'], [{'unit': 'EA', 'quantity': '6000.000'}])
        reserve = inventory_detail(stock['items'][0]['id'], self.db, self.qa)
        self.assertEqual(len(reserve['ledger']), 1)
        self.assertEqual(reserve['ledger'][0]['before_quantity'], '0.000')
        self.assertEqual(reserve['orders'], [])
        transformed = inventory_detail(report['lps'][0]['id'], self.db, self.qa)
        self.assertEqual(transformed['orders'][0]['id'], released.id)
        self.assertTrue(any(line['before_material'] != line['after_material'] for line in transformed['ledger']))
        escaped = inventory_list(q='%', stock_status='', offset=0, limit=25, db=self.db, user=self.qa)
        self.assertEqual(escaped['total'], 0)
