"""Add year-wise faculty student capacity and eligibility columns.

Revision ID: 0027_add_faculty_year_capacities
Revises: 0026_add_team_evaluations
Create Date: 2026-12-27 19:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0027_add_faculty_year_capacities"
down_revision: Union[str, Sequence[str], None] = "0026_add_team_evaluations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _add_column_if_missing(insp: sa.Inspector, table: str, col: sa.Column) -> None:
    if not insp.has_table(table):
        return
    existing = {c["name"] for c in insp.get_columns(table)}
    if col.name not in existing:
        op.add_column(table, col)


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    _add_column_if_missing(insp, "faculties", sa.Column("ii_year_capacity", sa.Integer(), nullable=True))
    _add_column_if_missing(insp, "faculties", sa.Column("iii_year_capacity", sa.Integer(), nullable=True))
    _add_column_if_missing(
        insp,
        "faculties",
        sa.Column(
            "is_eligible_for_selection",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
    )
    _add_column_if_missing(
        insp,
        "faculties",
        sa.Column("assisting_faculty_note", sa.String(length=255), nullable=True),
    )


def downgrade() -> None:
    pass
