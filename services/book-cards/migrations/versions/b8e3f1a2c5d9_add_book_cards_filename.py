"""add book_cards.filename

Revision ID: b8e3f1a2c5d9
Revises: a7d2e9c4b1f8
Create Date: 2027-01-01 12:00:00.000000

Имя исходного файла книги: задаётся при создании карточки (telegram-book-ingest
передаёт filename) и заполняется у ранее созданных карточек backfill-командой
из ingested_messages. Nullable — карточка без имени файла допустима.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# идентификатор ревизии
revision: str = 'b8e3f1a2c5d9'
down_revision: Union[str, None] = 'a7d2e9c4b1f8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'book_cards',
        sa.Column('filename', sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column('book_cards', 'filename')