import importlib.util
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session

from app import finance_models, models  # noqa: F401
from app.db import Base
from app.finance import CollectionInput, _collection_dict, _create_collection


VERSIONS = Path(__file__).resolve().parents[1] / 'alembic' / 'versions'
FINANCIAL = {
    'collections', 'commissions', 'commission_payments', 'commission_payment_allocations',
    'commission_refunds', 'expenses', 'expense_categories', 'daily_closures',
    'daily_closure_items', 'financial_reversals', 'visit_machine_reviews',
}


def _migration():
    spec = importlib.util.spec_from_file_location('reconcile_finance', VERSIONS / '0005_reconcile_finance_schema.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _legacy_schema(conn):
    Base.metadata.create_all(conn, tables=[
        table for table in Base.metadata.sorted_tables if table.name not in FINANCIAL
    ])
    conn.execute(text('DROP INDEX uq_machine_assignments_context'))
    conn.execute(text('DROP INDEX uq_visits_id_org_location'))
    source = (VERSIONS / '0004_finance_ledger_finance_ledger.py').read_text(encoding='utf-8')
    source = source.replace("    op.create_index('uq_machine_assignments_context', 'machine_assignments', ['id', 'organization_id', 'machine_id', 'location_id'], unique=True)\n", '')
    source = source.replace("    op.create_index('uq_visits_id_org_location', 'visits', ['id', 'organization_id', 'location_id'], unique=True)\n", '')
    for table, names in [
        ('collections', ('machine_type_id', 'zone_id', 'location_address', 'zone_name', 'latitude', 'longitude')),
        ('expenses', ('machine_type_id', 'zone_id')),
    ]:
        start = source.index(f"    op.create_table('{table}',")
        end = source.index(f"    op.create_index(op.f('ix_{table}_organization_id')", start)
        section = source[start:end]
        section = ''.join(line for line in section.splitlines(keepends=True)
                          if not any(f"'{name}'" in line for name in names)
                          and not (table == 'collections' and
                                   ("['assignment_id', 'organization_id', 'machine_id', 'location_id']" in line
                                    or "['visit_id', 'organization_id', 'location_id']" in line)))
        source = source[:start] + section + source[end:]
    for name in ('commission_refunds', 'daily_closures', 'financial_reversals'):
        source = source.replace(f"    sa.UniqueConstraint('id', 'organization_id', name='uq_{name}_id_org'),\n", '')
    start = source.index("    op.create_table('daily_closure_items',")
    end = source.index('\ndef downgrade():', start)
    source = source[:start] + source[end:]
    legacy = ModuleType('legacy_finance')
    exec(compile(source, str(VERSIONS / '0004_finance_ledger_finance_ledger.py'), 'exec'), legacy.__dict__)
    legacy.op = Operations(MigrationContext.configure(conn))
    legacy.upgrade()


def _upgrade(conn, monkeypatch):
    module = _migration()
    module.op = Operations(MigrationContext.configure(conn))
    monkeypatch.setattr(module.context, 'is_offline_mode', lambda: False)
    module.upgrade()


def test_reconcile_empty_legacy_schema(tmp_path, monkeypatch):
    engine = create_engine(f'sqlite:///{tmp_path / "legacy.db"}')
    with engine.begin() as conn:
        conn.exec_driver_sql('PRAGMA foreign_keys=ON')
        _legacy_schema(conn)
        _upgrade(conn, monkeypatch)
        inspector = inspect(conn)
        for table in FINANCIAL:
            assert {c['name'] for c in inspector.get_columns(table)} == set(Base.metadata.tables[table].columns.keys())
        assert any(c['name'] == 'uq_daily_closure_user_day' for c in inspector.get_unique_constraints('daily_closures'))
        assert any(c['name'] == 'uq_closure_item_collection' for c in inspector.get_unique_constraints('daily_closure_items'))
        _upgrade(conn, monkeypatch)
        with Session(bind=conn) as db:
            org = models.Organization(name='Test')
            db.add(org)
            db.flush()
            user = models.User(organization_id=org.id, name='Test', email='test@example.com', password_hash='unused')
            kind = models.MachineType(organization_id=org.id, code='T', name='Test')
            location = models.Location(organization_id=org.id, code='L', name='Test', commission_percent=Decimal('10'))
            db.add_all([user, kind, location])
            db.flush()
            machine = models.Machine(organization_id=org.id, machine_type_id=kind.id, code='M')
            db.add(machine)
            db.flush()
            db.add(models.MachineAssignment(organization_id=org.id, machine_id=machine.id, location_id=location.id))
            db.flush()
            data = CollectionInput(idempotency_key=uuid4(), machine_id=machine.id, location_id=location.id, amount='950')
            item = _create_collection(db, org, user, data, datetime.now(timezone.utc))
            assert _collection_dict(db, item)['commission_amount'] == '95.00'
    engine.dispose()


def test_reconcile_refuses_legacy_financial_data(tmp_path, monkeypatch):
    engine = create_engine(f'sqlite:///{tmp_path / "legacy-with-data.db"}')
    with engine.begin() as conn:
        _legacy_schema(conn)
        org_id = uuid4().hex
        conn.execute(text("INSERT INTO organizations (id, name, active, timezone, created_at) VALUES (:id, 'Test', 1, 'America/Mazatlan', CURRENT_TIMESTAMP)"), {'id': org_id})
        conn.execute(text("INSERT INTO expense_categories (id, organization_id, name, active) VALUES (:id, :org, 'Test', 1)"), {'id': uuid4().hex, 'org': org_id})
        with pytest.raises(RuntimeError, match='contiene operaciones'):
            _upgrade(conn, monkeypatch)
        assert conn.scalar(text('SELECT count(*) FROM expense_categories')) == 1
        assert 'machine_type_id' not in {c['name'] for c in inspect(conn).get_columns('collections')}
    engine.dispose()
