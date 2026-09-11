"""drop rag_sources row_count and columns_json

Revision ID: d28c9ed45dfb
Revises: f13cc2391631
Create Date: 2026-09-10 22:29:28.720196

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd28c9ed45dfb'
down_revision: Union[str, None] = 'f13cc2391631'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # CSV support was removed from RAG (see RAG_DESIGN.md / app/database_tool/)
    # -- structured/PII-shaped uploads now become a real SQL table instead of
    # an unconditionally-injected "known dataset facts" summary.
    op.drop_column('rag_sources', 'columns_json')
    op.drop_column('rag_sources', 'row_count')


def downgrade() -> None:
    op.add_column('rag_sources', sa.Column('row_count', sa.INTEGER(), nullable=True))
    op.add_column('rag_sources', sa.Column('columns_json', sa.TEXT(), nullable=True))
