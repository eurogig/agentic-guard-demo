"""add rag relevance gate to guardrail_config

Revision ID: f13cc2391631
Revises: 2e29d81584b0
Create Date: 2026-08-31 17:41:12.932033

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f13cc2391631'
down_revision: Union[str, None] = '2e29d81584b0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'guardrail_config',
        sa.Column('rag_relevance_gate_enabled', sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        'guardrail_config',
        sa.Column('rag_relevance_threshold', sa.Integer(), nullable=False, server_default='25'),
    )


def downgrade() -> None:
    op.drop_column('guardrail_config', 'rag_relevance_threshold')
    op.drop_column('guardrail_config', 'rag_relevance_gate_enabled')
