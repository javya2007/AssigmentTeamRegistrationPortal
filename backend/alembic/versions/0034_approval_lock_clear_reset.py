"""Add NOT_SELECTED approval status, allocation_version scoping, and cleared history tracking.

Revision ID: 0034_approval_lock_clear_reset
Revises: 0033_faculty_workflow_v2
Create Date: 2026-12-28 11:00:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text


revision = "0034_approval_lock_clear_reset"
down_revision = "0033_faculty_workflow_v2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)

    team_cols = {c["name"] for c in inspector.get_columns("teams")}
    if "allocation_version" not in team_cols:
        op.add_column(
            "teams",
            sa.Column(
                "allocation_version",
                sa.Integer(),
                nullable=False,
                server_default=sa.text("1"),
            ),
        )

    # Update ck_teams_approval_status to permit NOT_SELECTED
    if bind.dialect.name == "postgresql":
        op.execute(text("ALTER TABLE teams DROP CONSTRAINT IF EXISTS ck_teams_approval_status"))
        op.execute(
            text(
                "ALTER TABLE teams ADD CONSTRAINT ck_teams_approval_status "
                "CHECK (approval_status IN ('NOT_SELECTED', 'PENDING', 'APPROVED', 'REJECTED'))"
            )
        )

    hist_cols = {c["name"] for c in inspector.get_columns("faculty_selection_history")}
    if "is_active" not in hist_cols:
        op.add_column(
            "faculty_selection_history",
            sa.Column(
                "is_active",
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("true"),
            ),
        )
    if "cleared_by" not in hist_cols:
        op.add_column(
            "faculty_selection_history",
            sa.Column("cleared_by", sa.String(length=120), nullable=True),
        )
    if "cleared_at" not in hist_cols:
        op.add_column(
            "faculty_selection_history",
            sa.Column("cleared_at", sa.DateTime(timezone=True), nullable=True),
        )

    pts_cols = {c["name"] for c in inspector.get_columns("project_title_submissions")}
    if "allocation_version" not in pts_cols:
        op.add_column(
            "project_title_submissions",
            sa.Column(
                "allocation_version",
                sa.Integer(),
                nullable=False,
                server_default=sa.text("1"),
            ),
        )

    pr_cols = {c["name"] for c in inspector.get_columns("project_reviews")}
    if "allocation_version" not in pr_cols:
        op.add_column(
            "project_reviews",
            sa.Column(
                "allocation_version",
                sa.Integer(),
                nullable=False,
                server_default=sa.text("1"),
            ),
        )


def downgrade() -> None:
    pass
