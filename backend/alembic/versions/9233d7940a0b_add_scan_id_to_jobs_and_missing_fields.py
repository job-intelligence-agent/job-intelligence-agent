"""add_scan_id_to_jobs_and_missing_fields

Revision ID: 9233d7940a0b
Revises: 662ca6c95129
Create Date: 2026-05-06 20:49:24.395280

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9233d7940a0b'
down_revision: Union[str, Sequence[str], None] = '662ca6c95129'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # jobs already has scan_id/is_remote/is_stale/match_score from a prior manual migration
    # only add truly missing columns
    op.add_column('resumes', sa.Column('file_type', sa.String(length=16), nullable=True))
    op.add_column('resumes', sa.Column('is_active', sa.Boolean(), nullable=True))
    op.add_column('scans', sa.Column('cost_usd_estimated', sa.Float(), nullable=True))
    op.add_column('scans', sa.Column('last_checkpoint_at', sa.DateTime(), nullable=True))
    op.add_column('scans', sa.Column('error_message', sa.Text(), nullable=True))
    op.add_column('skills', sa.Column('displacement_expires_at', sa.DateTime(), nullable=True))
    op.add_column('skills', sa.Column('confidence', sa.Float(), nullable=True))
    op.add_column('skills', sa.Column('ai_risk_trajectory', sa.String(length=32), nullable=True))
    op.add_column('skills', sa.Column('bridge_recommendation', sa.Text(), nullable=True))
    op.add_column('skills', sa.Column('displacement_model', sa.String(length=64), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('skills', 'displacement_model')
    op.drop_column('skills', 'bridge_recommendation')
    op.drop_column('skills', 'ai_risk_trajectory')
    op.drop_column('skills', 'confidence')
    op.drop_column('skills', 'displacement_expires_at')
    op.drop_column('scans', 'error_message')
    op.drop_column('scans', 'last_checkpoint_at')
    op.drop_column('scans', 'cost_usd_estimated')
    op.drop_column('resumes', 'is_active')
    op.drop_column('resumes', 'file_type')
