"""book_metadata.isbn -> nullable

Revision ID: 061ff949630f
Revises: 1a0a84ed9061
Create Date: 2026-12-31 21:30:00.000000

Книги, для которых метаданные не найдены ни в одном источнике, получают
карточку без библиографии: ISBN может отсутствовать (NULL), если его не удалось
извлечь из Markdown. Изменение аддитивно и обратно совместимо — старый код
продолжает читать записи с isbn = NULL.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# идентификатор ревизии
revision: str = '061ff949630f'
down_revision: Union[str, None] = '1a0a84ed9061'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ISBN становится необязательным: карточка без библиографии может не иметь ISBN
    op.alter_column('book_metadata', 'isbn', existing_type=sa.Text(), nullable=True)


def downgrade() -> None:
    # Обратное действие. Не пройдёт, если есть записи с isbn = NULL — их нужно
    # сначала удалить или заполнить (иначе NOT NULL нарушается).
    op.alter_column('book_metadata', 'isbn', existing_type=sa.Text(), nullable=False)