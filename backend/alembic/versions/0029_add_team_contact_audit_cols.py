"""Add updated_at and updated_by audit columns to teams table.

Revision ID: 0029_add_team_contact_audit_cols
Revises: 0028_add_team_approval_workflow
Create Date: 2026-12-27 23:10:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0029_add_team_contact_audit_cols"
down_revision = "0028_add_team_approval_workflow"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "teams" not in set(insp.get_table_names()):
        return

    existing_cols = {c["name"] for c in insp.get_columns("teams")}
    if "updated_at" not in existing_cols:
        op.add_column(
            "teams",
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        )
    if "updated_by" not in existing_cols:
        op.add_column(
            "teams",
            sa.Column("updated_by", sa.String(length=64), nullable=True),
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "teams" not in set(insp.get_table_names()):
        return

    existing_cols = {c["name"] for c in insp.get_columns("teams")}
    if "updated_by" in existing_cols:
        op.drop_column("teams", "updated_by")
    if "updated_at" in existing_cols:
        op.drop_column("teams", "updated_at")
