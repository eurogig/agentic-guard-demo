"""add rag_sources row_count and columns_json

Revision ID: 2e29d81584b0
Revises: 65575e6fc9e6
Create Date: 2026-08-30 18:21:53.763048

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '2e29d81584b0'
down_revision: Union[str, None] = '65575e6fc9e6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('rag_sources', sa.Column('row_count', sa.Integer(), nullable=True))
    op.add_column('rag_sources', sa.Column('columns_json', sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column('rag_sources', 'columns_json')
    op.drop_column('rag_sources', 'row_count')
