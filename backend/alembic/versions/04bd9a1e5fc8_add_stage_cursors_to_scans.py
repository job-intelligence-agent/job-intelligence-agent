"""add_stage_cursors_to_scans

Revision ID: 04bd9a1e5fc8
Revises: f3c92a4d7b1e
Create Date: 2026-05-07 13:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '04bd9a1e5fc8'
down_revision: Union[str, Sequence[str], None] = 'f3c92a4d7b1e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('scans', sa.Column('nlp_cursor', sa.Integer(), nullable=True))
    op.add_column('scans', sa.Column('displacement_cursor', sa.Integer(), nullable=True))
    op.add_column('scans', sa.Column('current_operation', sa.String(length=512), nullable=True))


def downgrade() -> None:
    op.drop_column('scans', 'current_operation')
    op.drop_column('scans', 'displacement_cursor')
    op.drop_column('scans', 'nlp_cursor')
