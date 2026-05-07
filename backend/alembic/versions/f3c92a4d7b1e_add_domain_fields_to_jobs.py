"""add_domain_fields_to_jobs

Revision ID: f3c92a4d7b1e
Revises: e2a85b13fa01
Create Date: 2026-05-07 13:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f3c92a4d7b1e'
down_revision: Union[str, Sequence[str], None] = 'e2a85b13fa01'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'jobs',
        sa.Column('domain_confidence', sa.Float(), nullable=True),
    )
    op.add_column(
        'jobs',
        sa.Column('is_adjacent', sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column('jobs', 'is_adjacent')
    op.drop_column('jobs', 'domain_confidence')
