"""add_skill_observations

Revision ID: h7e91c4d3a82
Revises: g1d8c5e2f7a3
Create Date: 2026-05-07 14:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'h7e91c4d3a82'
down_revision: Union[str, Sequence[str], None] = 'g1d8c5e2f7a3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'skill_observations',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('canonical_name', sa.String(length=256), nullable=False),
        sa.Column('posted_at_week', sa.DateTime(), nullable=False),
        sa.Column('job_external_id', sa.String(length=256), nullable=True),
        sa.Column('job_company', sa.String(length=256), nullable=True),
        sa.Column('job_source', sa.String(length=64), nullable=True),
        sa.Column('scan_id', sa.Integer(), nullable=False),
        sa.Column('observed_at', sa.DateTime(), nullable=False),
    )
    op.create_index(
        'ix_skill_observations_canonical_name',
        'skill_observations', ['canonical_name'],
    )
    op.create_index(
        'ix_skill_observations_posted_at_week',
        'skill_observations', ['posted_at_week'],
    )
    op.create_index(
        'ix_skill_observations_scan_id',
        'skill_observations', ['scan_id'],
    )
    op.create_index(
        'ix_skill_obs_canon_week',
        'skill_observations', ['canonical_name', 'posted_at_week'],
    )


def downgrade() -> None:
    op.drop_index('ix_skill_obs_canon_week', table_name='skill_observations')
    op.drop_index('ix_skill_observations_scan_id', table_name='skill_observations')
    op.drop_index('ix_skill_observations_posted_at_week', table_name='skill_observations')
    op.drop_index('ix_skill_observations_canonical_name', table_name='skill_observations')
    op.drop_table('skill_observations')
