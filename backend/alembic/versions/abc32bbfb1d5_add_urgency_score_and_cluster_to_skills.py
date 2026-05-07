"""add_urgency_score_and_cluster_to_skills

Revision ID: abc32bbfb1d5
Revises: 9233d7940a0b
Create Date: 2026-05-07 03:34:34.994676

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'abc32bbfb1d5'
down_revision: Union[str, Sequence[str], None] = '9233d7940a0b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('skills', sa.Column('urgency_score', sa.Float(), nullable=True))
    op.add_column('skills', sa.Column('cluster_id', sa.String(length=64), nullable=True))
    op.add_column('skills', sa.Column('ai_tasks_pct', sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column('skills', 'ai_tasks_pct')
    op.drop_column('skills', 'cluster_id')
    op.drop_column('skills', 'urgency_score')
