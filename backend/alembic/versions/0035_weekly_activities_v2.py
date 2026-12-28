"""Extend weekly_activities & weekly_progress and add weekly_activity_attachments.

Revision ID: 0035_weekly_activities_v2
Revises: 0034_approval_lock_clear_reset
Create Date: 2026-12-28 14:15:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text


revision = "0035_weekly_activities_v2"
down_revision = "0034_approval_lock_clear_reset"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)

    act_cols = {c["name"] for c in inspector.get_columns("weekly_activities")}
    for col_name, col_type in [
        ("requirements", sa.Text()),
        ("reference_links", sa.Text()),
        ("instructions", sa.Text()),
        ("review_status", sa.String(length=30)),
        ("faculty_remarks", sa.Text()),
        ("reviewed_by_faculty_id", sa.Integer()),
        ("reviewed_at", sa.DateTime(timezone=True)),
    ]:
        if col_name not in act_cols:
            op.add_column("weekly_activities", sa.Column(col_name, col_type, nullable=True))
    if "is_locked" not in act_cols:
        op.add_column(
            "weekly_activities",
            sa.Column(
                "is_locked",
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("false"),
            ),
        )

    prog_cols = {c["name"] for c in inspector.get_columns("weekly_progress")}
    for col_name, col_type in [
        ("work_completed", sa.Text()),
        ("challenges_faced", sa.Text()),
        ("github_url", sa.String(length=500)),
        ("deployment_url", sa.String(length=500)),
        ("faculty_remarks", sa.Text()),
        ("reviewed_by_faculty_id", sa.Integer()),
        ("reviewed_at", sa.DateTime(timezone=True)),
    ]:
        if col_name not in prog_cols:
            op.add_column("weekly_progress", sa.Column(col_name, col_type, nullable=True))

    if bind.dialect.name == "postgresql":
        op.execute(text("ALTER TABLE weekly_progress DROP CONSTRAINT IF EXISTS ck_weekly_progress_status"))
        op.execute(
            text(
                "ALTER TABLE weekly_progress ADD CONSTRAINT ck_weekly_progress_status "
                "CHECK (status IN ('NOT_STARTED', 'IN_PROGRESS', 'SUBMITTED', 'UNDER_REVIEW', 'COMPLETED', 'REVISION_REQUIRED'))"
            )
        )

    existing_tables = set(inspector.get_table_names())
    if "weekly_activity_attachments" not in existing_tables:
        op.create_table(
            "weekly_activity_attachments",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("activity_id", sa.Integer(), nullable=False),
            sa.Column("progress_id", sa.Integer(), nullable=False),
            sa.Column("team_id", sa.Integer(), nullable=False),
            sa.Column("attachment_kind", sa.String(length=20), nullable=False),
            sa.Column("file_name", sa.String(length=255), nullable=False),
            sa.Column("content_type", sa.String(length=100), nullable=False),
            sa.Column("file_size_bytes", sa.Integer(), nullable=False),
            sa.Column("file_data", sa.LargeBinary(), nullable=False),
            sa.Column("uploaded_by", sa.String(length=64), nullable=False),
            sa.Column(
                "uploaded_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("CURRENT_TIMESTAMP"),
                nullable=False,
            ),
            sa.ForeignKeyConstraint(["activity_id"], ["weekly_activities.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["progress_id"], ["weekly_progress.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["team_id"], ["teams.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            "ix_weekly_activity_attachments_activity_id",
            "weekly_activity_attachments",
            ["activity_id"],
        )
        op.create_index(
            "ix_weekly_activity_attachments_progress_id",
            "weekly_activity_attachments",
            ["progress_id"],
        )
        op.create_index(
            "ix_weekly_activity_attachments_team_id",
            "weekly_activity_attachments",
            ["team_id"],
        )


def downgrade() -> None:
    pass
