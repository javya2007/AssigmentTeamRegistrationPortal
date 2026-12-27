"""Add weekly_activities and weekly_progress tables.

Revision ID: 0031_add_weekly_activities
Revises: 0030_add_project_title_workflow
Create Date: 2026-12-27 23:25:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0031_add_weekly_activities"
down_revision = "0030_add_project_title_workflow"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = set(insp.get_table_names())

    if "weekly_activities" not in tables:
        op.create_table(
            "weekly_activities",
            sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
            sa.Column(
                "faculty_id",
                sa.Integer(),
                sa.ForeignKey("faculties.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "team_id",
                sa.Integer(),
                sa.ForeignKey("teams.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("week_number", sa.Integer(), nullable=False),
            sa.Column("title", sa.String(length=250), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("expected_work", sa.Text(), nullable=False),
            sa.Column("start_date", sa.Date(), nullable=False),
            sa.Column("due_date", sa.Date(), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.CheckConstraint(
                "week_number BETWEEN 1 AND 52",
                name="ck_weekly_activities_week_number",
            ),
        )
        op.create_index("ix_weekly_activities_faculty_id", "weekly_activities", ["faculty_id"])
        op.create_index("ix_weekly_activities_team_id", "weekly_activities", ["team_id"])
        op.create_index("ix_weekly_activities_due_date", "weekly_activities", ["due_date"])

    if "weekly_progress" not in tables:
        op.create_table(
            "weekly_progress",
            sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
            sa.Column(
                "activity_id",
                sa.Integer(),
                sa.ForeignKey("weekly_activities.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "team_id",
                sa.Integer(),
                sa.ForeignKey("teams.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "status",
                sa.String(length=20),
                nullable=False,
                server_default="NOT_STARTED",
            ),
            sa.Column("work_summary", sa.Text(), nullable=True),
            sa.Column("submitted_by", sa.String(length=64), nullable=False),
            sa.Column(
                "submitted_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.CheckConstraint(
                "status IN ('NOT_STARTED', 'IN_PROGRESS', 'COMPLETED')",
                name="ck_weekly_progress_status",
            ),
        )
        op.create_index("ix_weekly_progress_activity_id", "weekly_progress", ["activity_id"])
        op.create_index("ix_weekly_progress_team_id", "weekly_progress", ["team_id"])
        op.create_index("ix_weekly_progress_status", "weekly_progress", ["status"])


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = set(insp.get_table_names())
    if "weekly_progress" in tables:
        op.drop_table("weekly_progress")
    if "weekly_activities" in tables:
        op.drop_table("weekly_activities")
