"""Synchronize schema with production revision cd71c6857bda.

Revision ID: cd71c6857bda
Revises: 0001_initial_schema
Create Date: 2026-12-27 01:40:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.database import Base, import_all_models

revision: str = "cd71c6857bda"
down_revision: Union[str, Sequence[str], None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _add_column_if_missing(
    insp: sa.Inspector,
    table_name: str,
    column: sa.Column,
) -> None:
    if not insp.has_table(table_name):
        return
    existing = {c["name"] for c in insp.get_columns(table_name)}
    if column.name not in existing:
        op.add_column(table_name, column)


def upgrade() -> None:
    import_all_models()
    bind = op.get_bind()

    # Idempotently create any tables not yet present without touching existing tables or data.
    Base.metadata.create_all(bind=bind, checkfirst=True)

    insp = sa.inspect(bind)

    # Idempotently ensure newer columns on students table exist.
    _add_column_if_missing(insp, "students", sa.Column("branch", sa.String(length=40), nullable=True))
    _add_column_if_missing(insp, "students", sa.Column("year", sa.String(length=20), nullable=True))
    _add_column_if_missing(insp, "students", sa.Column("academic_year", sa.String(length=20), nullable=True))
    _add_column_if_missing(insp, "students", sa.Column("semester", sa.String(length=20), nullable=True))
    _add_column_if_missing(insp, "students", sa.Column("group_name", sa.String(length=10), nullable=True))
    _add_column_if_missing(insp, "students", sa.Column("credits", sa.Numeric(precision=6, scale=2), nullable=True))


def downgrade() -> None:
    # Non-destructive: preserve all existing production tables and records.
    pass
