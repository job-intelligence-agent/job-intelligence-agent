"""add_first_seen_at_to_jobs

Revision ID: e2a85b13fa01
Revises: d1f47a3c8e92
Create Date: 2026-05-07 12:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e2a85b13fa01'
down_revision: Union[str, Sequence[str], None] = 'd1f47a3c8e92'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'jobs',
        sa.Column('first_seen_at', sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column('jobs', 'first_seen_at')
