from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import inspect

from app.db import make_engine
from app.models import Base
from tests.conftest import alembic_config

DOC_TABLES = {
    "messages", "files", "invoices", "invoice_fields", "line_items", "freight_refs", "runs",
    "run_steps", "duplicate_matches", "vendors", "vendor_aliases", "purchase_orders",
    "po_ledger", "rules", "audit_log", "duplicate_groups",
}  # fmt: skip


def test_fresh_database_has_the_16_documented_tables_plus_our_additions(engine):
    tables = set(inspect(engine).get_table_names()) - {"alembic_version"}
    assert len(DOC_TABLES) == 16
    assert tables == DOC_TABLES | {"jobs", "users", "po_lines", "file_contents"}


def test_migration_matches_models(engine):
    with engine.connect() as connection:
        diff = compare_metadata(MigrationContext.configure(connection), Base.metadata)
    if engine.dialect.name == "postgresql":
        # Text is unlimited there on purpose, as it is in SQLite (migration 0006).
        diff = [d for d in diff if not (isinstance(d, list) and d[0][0] == "modify_type")]
    assert diff == []


def test_downgrade_then_upgrade_again(db_url):
    config = alembic_config(db_url)
    command.upgrade(config, "head")
    command.downgrade(config, "base")
    engine = make_engine(db_url)
    assert inspect(engine).get_table_names() == ["alembic_version"]
    engine.dispose()
    command.upgrade(config, "head")
