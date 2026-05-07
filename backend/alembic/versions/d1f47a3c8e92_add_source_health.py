"""add_source_health

Revision ID: d1f47a3c8e92
Revises: abc32bbfb1d5
Create Date: 2026-05-07 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd1f47a3c8e92'
down_revision: Union[str, Sequence[str], None] = 'abc32bbfb1d5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'source_health',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('source', sa.String(length=64), nullable=False),
        sa.Column('last_checked', sa.DateTime(), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False, server_default='unknown'),
        sa.Column('jobs_returned', sa.Integer(), nullable=True),
        sa.Column('duration_seconds', sa.Integer(), nullable=True),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column(
            'consecutive_failures',
            sa.Integer(),
            nullable=False,
            server_default='0',
        ),
        sa.UniqueConstraint('source', name='uq_source_health_source'),
    )
    op.create_index(
        'ix_source_health_source',
        'source_health',
        ['source'],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index('ix_source_health_source', table_name='source_health')
    op.drop_table('source_health')
