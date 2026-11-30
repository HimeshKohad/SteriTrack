import importlib.util
from pathlib import Path
import unittest

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text


def load_migration(filename):
    path = Path(__file__).resolve().parents[1] / 'migrations' / 'versions' / filename
    spec = importlib.util.spec_from_file_location(filename, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class MigrationTests(unittest.TestCase):
    def test_fresh_and_existing_data_upgrade(self):
        engine = create_engine('sqlite://')
        with engine.begin() as connection:
            with Operations.context(MigrationContext.configure(connection)):
                load_migration('0001_initial_schema.py').upgrade()
                self.assertNotIn('active', {column['name'] for column in inspect(connection).get_columns('batches')})
                connection.execute(text("INSERT INTO batches (id, lot_code) VALUES ('existing', 'PRESERVED-LOT')"))
                migration = load_migration('0002_admin_archiving.py')
                migration.upgrade()
                self.assertTrue(connection.execute(text("SELECT active FROM batches WHERE id='existing'")).scalar())
                for table in ('batches', 'locations', 'production_orders', 'process_orders'):
                    self.assertIn('active', {column['name'] for column in inspect(connection).get_columns(table)})
                self.assertEqual(connection.execute(text("SELECT lot_code FROM batches WHERE id='existing'")).scalar(), 'PRESERVED-LOT')
                load_migration('0003_edhr_snapshots.py').upgrade()
                self.assertIn('edhr_documents', inspect(connection).get_table_names())
                self.assertEqual(connection.execute(text('SELECT count(*) FROM edhr_documents')).scalar(), 0)
                load_migration('0004_lp_transactions.py').upgrade()
                self.assertIn('master_license_plates', inspect(connection).get_table_names())
                self.assertIn('parent_mlp_id', {column['name'] for column in inspect(connection).get_columns('license_plates')})
                self.assertIn('details', {column['name'] for column in inspect(connection).get_columns('inventory_transactions')})
                self.assertTrue(any('quantity >= 0' in item['sqltext'] for item in inspect(connection).get_check_constraints('license_plates')))
                self.assertEqual(connection.execute(text("SELECT lot_code FROM batches WHERE id='existing'")).scalar(), 'PRESERVED-LOT')
        engine.dispose()
