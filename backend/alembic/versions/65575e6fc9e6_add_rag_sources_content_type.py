"""add rag_sources.content_type

Revision ID: 65575e6fc9e6
Revises: 29fb16ea69d1
Create Date: 2026-08-29 10:13:01.829823

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '65575e6fc9e6'
down_revision: Union[str, None] = '29fb16ea69d1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('rag_sources', sa.Column('content_type', sa.String(length=16), nullable=True))


def downgrade() -> None:
    op.drop_column('rag_sources', 'content_type')
