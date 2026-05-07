"""add_base_scan_id_to_scans

Revision ID: g1d8c5e2f7a3
Revises: 04bd9a1e5fc8
Create Date: 2026-05-07 14:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'g1d8c5e2f7a3'
down_revision: Union[str, Sequence[str], None] = '04bd9a1e5fc8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'scans',
        sa.Column('base_scan_id', sa.Integer(), nullable=True),
    )
    # No FK constraint on SQLite (would require batch_alter_table); the column
    # is interpreted by application code as a soft reference to scans.id.


def downgrade() -> None:
    op.drop_column('scans', 'base_scan_id')
