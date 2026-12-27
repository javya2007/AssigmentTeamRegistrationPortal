"""Add team approval workflow columns to teams table.

Revision ID: 0028_add_team_approval_workflow
Revises: 0027_add_faculty_year_capacities
Create Date: 2026-12-27 19:20:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0028_add_team_approval_workflow"
down_revision: Union[str, Sequence[str], None] = "0027_add_faculty_year_capacities"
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

    _add_column_if_missing(
        insp,
        "teams",
        sa.Column(
            "approval_status",
            sa.String(length=20),
            server_default=sa.text("'PENDING'"),
            nullable=False,
        ),
    )
    _add_column_if_missing(insp, "teams", sa.Column("approved_by", sa.Integer(), nullable=True))
    _add_column_if_missing(
        insp, "teams", sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True)
    )
    _add_column_if_missing(insp, "teams", sa.Column("rejected_by", sa.Integer(), nullable=True))
    _add_column_if_missing(
        insp, "teams", sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=True)
    )
    _add_column_if_missing(insp, "teams", sa.Column("rejection_reason", sa.Text(), nullable=True))

    if insp.has_table("teams"):
        existing_indexes = {idx["name"] for idx in insp.get_indexes("teams")}
        if "ix_teams_approval_status" not in existing_indexes:
            op.create_index("ix_teams_approval_status", "teams", ["approval_status"], unique=False)


def downgrade() -> None:
    pass
