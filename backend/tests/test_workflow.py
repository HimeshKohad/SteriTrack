"""Isolated workflow regression checks; SQLite does not verify PostgreSQL row locking."""
import os
import unittest
from unittest.mock import patch

os.environ.setdefault("DATABASE_URL", "sqlite://")

from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import seed
from app.api.orders import (
    complete_process_order, edhr, move_to_next_location, record_cycle_disposition,
    run_cycle_attempt, start_process_order, submit_checklist, update_process_order_links,
)
from app.api.reviews import production_decision, qa_decision
from app.models import Base, FormVersion, ProcessOrder, User, LicensePlate, Material, MaterialTransformationMap, ProcessOrderLP, InventoryTransaction, AuditEvent
from app.schemas import CycleRequest, DispositionRequest, FormSubmit, LinkUpdate, ReviewDecision
from app.security import allow_roles


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        factory = sessionmaker(self.engine, expire_on_commit=False, autoflush=False)
        with patch.object(seed, "SessionLocal", factory):
            seed.seed()
        self.db = factory()
        self.users = {u.username: u for u in self.db.scalars(select(User)).all()}
        self.orders = self.db.scalars(select(ProcessOrder).order_by(ProcessOrder.order_number)).all()
        self.order = self.orders[0]
        self.operator = self.users["operator"]
        self.qa = self.users["qa"]
        self.production = self.users["production"]

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def blocked(self, action, message):
        with self.assertRaises(HTTPException) as caught:
            action()
        self.assertIn(message, str(caught.exception.detail))
        self.db.rollback()

    def advance_to_review(self):
        before = start_process_order(self.order.id, self.db, self.operator)
        self.blocked(lambda: start_process_order(self.orders[1].id, self.db, self.operator), "PROC-26001")
        self.blocked(lambda: update_process_order_links(self.order.id,
            LinkUpdate(lp_ids=[p['id'] for p in before['lps']], production_order_ids=[p['id'] for p in before['production_orders']]),
            self.db, self.users['admin']), "frozen")
        move_to_next_location(self.order.id, self.db, self.operator)
        self.blocked(lambda: move_to_next_location(self.order.id, self.db, self.operator), "passing")
        run_cycle_attempt(self.order.id, CycleRequest(outcome="FAIL"), self.db, self.operator)
        self.blocked(lambda: run_cycle_attempt(self.order.id, CycleRequest(outcome="PASS"), self.db, self.operator), "disposition")
        record_cycle_disposition(self.order.id, DispositionRequest(comments="Failure reviewed; retry authorized."), self.db, self.qa)
        after = run_cycle_attempt(self.order.id, CycleRequest(outcome="PASS"), self.db, self.operator)
        for original, transformed in zip(before['lps'], after['lps'], strict=True):
            self.assertEqual(original['id'], transformed['id'])
            self.assertEqual(original['batch'], transformed['batch'])
            self.assertEqual(original['quantity'], transformed['quantity'])
            self.assertEqual(transformed['material_code'], 'CBRS350')
        self.blocked(lambda: run_cycle_attempt(self.order.id, CycleRequest(outcome="FAIL"), self.db, self.operator), "already recorded")
        move_to_next_location(self.order.id, self.db, self.operator)
        submit_checklist(self.order.id, self.checklist(), self.db, self.operator)
        result = complete_process_order(self.order.id, self.db, self.operator)
        self.assertTrue(all(lp['status'] == 'QUALITY_HOLD' for lp in result['lps']))

    @staticmethod
    def checklist():
        return FormSubmit(visual_check="PASS", packaging_check="PASS", count_confirmed=True, operator_note="Quantity and packaging verified.")

    def test_failure_retry_correction_and_sequential_release(self):
        self.advance_to_review()
        approve = ReviewDecision(decision="APPROVE", comments="Record reviewed.")
        reject = ReviewDecision(decision="REJECT", comments="Please clarify the inspection note.")
        self.blocked(lambda: production_decision(self.order.id, approve, self.db, self.production), "before QA")
        qa_decision(self.order.id, approve, self.db, self.qa)
        rejected = production_decision(self.order.id, reject, self.db, self.production)
        self.assertEqual(rejected['status'], 'COMPLETED')
        self.assertEqual(rejected['rejection_reason'], reject.comments)
        original_form = self.db.scalar(select(FormVersion))
        original_version_id = original_form.id
        original_form.published = False
        self.db.add(FormVersion(name='New checklist', version=2, definition_json='{}', published=True))
        self.db.commit()
        submit_checklist(self.order.id, self.checklist(), self.db, self.operator)
        self.blocked(lambda: production_decision(self.order.id, approve, self.db, self.production), "before QA")
        qa_decision(self.order.id, approve, self.db, self.qa)
        released = production_decision(self.order.id, approve, self.db, self.production)
        self.assertEqual(released['status'], 'RELEASED')
        self.assertTrue(all(lp['status'] == 'AVAILABLE' for lp in released['lps']))
        report = edhr(self.order.id, self.db, self.qa)
        self.assertEqual(len(report['cycle_attempts']), 2)
        self.assertEqual(len(report['form_history']), 2)
        self.assertEqual({form['version_number'] for form in report['form_history']}, {1})
        self.assertEqual(released['form']['version_id'], original_version_id)
        self.assertEqual(len(report['approvals']), 4)
        self.assertEqual([a['revision'] for a in report['approvals']], [1, 1, 2, 2])
        self.assertIn('RETRY_AUTHORIZED', [event['action'] for event in report['audit']])

    def test_start_requires_published_form(self):
        form = self.db.scalar(select(FormVersion))
        form.published = False
        self.db.commit()
        self.blocked(lambda: start_process_order(self.order.id, self.db, self.operator), 'published checklist')

    def test_start_rejects_mixed_sterile_stock_without_changing_order_or_balances(self):
        lps = self.db.scalars(select(LicensePlate).join(ProcessOrderLP).where(
            ProcessOrderLP.process_order_id == self.order.id)).all()
        sterile = self.db.scalar(select(Material).where(Material.code == 'CBRS350'))
        lps[0].material_id = sterile.id
        self.db.commit()
        original = {lp.id: (lp.material_id, lp.quantity, lp.status, lp.version) for lp in lps}
        ledger_before = len(self.db.scalars(select(InventoryTransaction)).all())
        audit_before = len(self.db.scalars(select(AuditEvent)).all())
        self.blocked(lambda: start_process_order(self.order.id, self.db, self.operator), 'cannot be started with sterilized material')
        self.assertEqual(self.order.status, 'ASSIGNED')
        self.assertIsNone(self.order.started_at)
        for lp in lps:
            self.assertEqual((lp.material_id, lp.quantity, lp.status, lp.version), original[lp.id])
        self.assertEqual(len(self.db.scalars(select(InventoryTransaction)).all()), ledger_before)
        self.assertEqual(len(self.db.scalars(select(AuditEvent)).all()), audit_before)

    def test_start_requires_active_mapping_and_destination(self):
        mapping = self.db.scalar(select(MaterialTransformationMap))
        mapping.active = False
        self.db.commit()
        self.blocked(lambda: start_process_order(self.order.id, self.db, self.operator), 'no active sterilization mapping')
        mapping.active = True
        target = self.db.get(Material, mapping.to_material_id)
        target.active = False
        self.db.commit()
        self.blocked(lambda: start_process_order(self.order.id, self.db, self.operator), 'destination material CBRS350')
        self.assertEqual(self.order.status, 'ASSIGNED')
        target.active = True
        self.db.commit()
        self.assertEqual(start_process_order(self.order.id, self.db, self.operator)['status'], 'IN_PROGRESS')

    def test_release_rolls_back_if_snapshot_creation_fails(self):
        self.advance_to_review()
        approve = ReviewDecision(decision='APPROVE', comments='Record reviewed for release.')
        qa_decision(self.order.id, approve, self.db, self.qa)
        with patch('app.api.reviews.create_final_snapshot', side_effect=RuntimeError('Simulated snapshot failure')):
            with self.assertRaises(RuntimeError):
                production_decision(self.order.id, approve, self.db, self.production)
        self.db.rollback()
        report = edhr(self.order.id, self.db, self.qa)
        self.assertEqual(report['status'], 'COMPLETED')
        self.assertEqual(report['review_status'], 'PENDING_PRODUCTION')
        self.assertTrue(all(lp['status'] == 'QUALITY_HOLD' for lp in report['lps']))
        self.assertEqual([decision['stage'] for decision in report['approvals']], ['QA_SUPERVISOR'])

    def test_role_dependency_rejects_wrong_role(self):
        with self.assertRaises(HTTPException) as caught:
            allow_roles('QA_SUPERVISOR')(self.operator)
        self.assertEqual(caught.exception.status_code, 403)
        self.assertEqual(allow_roles('QA_SUPERVISOR')(self.qa).id, self.qa.id)


if __name__ == '__main__':
    unittest.main()
