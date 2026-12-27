"""Add student batch columns (academic_year, semester, credits) idempotently.

Revision ID: 0025_sync_student_batch_cols
Revises: cd71c6857bda
Create Date: 2026-12-27 10:55:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0025_sync_student_batch_cols"
down_revision: Union[str, Sequence[str], None] = "cd71c6857bda"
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
    bind = op.get_bind()
    insp = sa.inspect(bind)

    _add_column_if_missing(
        insp, "students", sa.Column("academic_year", sa.String(length=20), nullable=True)
    )
    _add_column_if_missing(
        insp, "students", sa.Column("semester", sa.String(length=20), nullable=True)
    )
    _add_column_if_missing(
        insp,
        "students",
        sa.Column("credits", sa.Numeric(precision=6, scale=2), nullable=True),
    )

    if insp.has_table("students"):
        existing_indexes = {idx["name"] for idx in insp.get_indexes("students")}
        if "ix_students_semester" not in existing_indexes:
            op.create_index("ix_students_semester", "students", ["semester"], unique=False)


def downgrade() -> None:
    # Non-destructive: preserve existing student batch data.
    pass
