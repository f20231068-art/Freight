"""recycle bin for deleted invoices (D-93)

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa
from alembic import op

from app.types import UTCDateTime

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("invoices") as batch:
        batch.add_column(sa.Column("deleted_at", UTCDateTime(), nullable=True))
        batch.add_column(sa.Column("deleted_by", sa.String(length=80), nullable=True))
        batch.add_column(sa.Column("deleted_reason", sa.String(length=60), nullable=True))
        batch.add_column(sa.Column("deleted_from", sa.String(length=32), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("invoices") as batch:
        for name in ("deleted_from", "deleted_reason", "deleted_by", "deleted_at"):
            batch.drop_column(name)
