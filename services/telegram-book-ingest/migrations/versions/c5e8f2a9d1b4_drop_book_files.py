"""drop book_files and its foreign key

Карточки книг вынесены в сервис book-cards: таблица book_files и внешний ключ
ingested_messages.book_sha256 больше не нужны. Связь с карточкой остаётся
по значению sha256 на уровне приложения.

Revision ID: c5e8f2a9d1b4
Revises: b95a2de03153
Create Date: 2026-12-27 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# идентификатор ревизии
revision: str = 'c5e8f2a9d1b4'
down_revision: Union[str, None] = 'b95a2de03153'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint(
        'ingested_messages_book_sha256_fkey', 'ingested_messages', type_='foreignkey'
    )
    op.drop_table('book_files')


def downgrade() -> None:
    op.create_table(
        'book_files',
        sa.Column('sha256', sa.CHAR(length=64), nullable=False),
        sa.Column('s3_key', sa.Text(), nullable=False),
        sa.Column('size_bytes', sa.BigInteger(), nullable=False),
        sa.Column('mime_type', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('sha256'),
    )
    op.create_foreign_key(
        'ingested_messages_book_sha256_fkey',
        'ingested_messages',
        'book_files',
        ['book_sha256'],
        ['sha256'],
    )