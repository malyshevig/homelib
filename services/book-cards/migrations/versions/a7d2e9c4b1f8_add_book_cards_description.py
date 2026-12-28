"""add book_cards.description

Revision ID: a7d2e9c4b1f8
Revises: f3c9a1b2d4e7
Create Date: 2026-12-28 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# идентификатор ревизии
revision: str = 'a7d2e9c4b1f8'
down_revision: Union[str, None] = 'f3c9a1b2d4e7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Описание книги задаётся при создании карточки; nullable, backfill не нужен
    op.add_column(
        'book_cards',
        sa.Column('description', sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column('book_cards', 'description')
