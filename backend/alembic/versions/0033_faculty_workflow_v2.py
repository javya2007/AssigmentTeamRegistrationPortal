"""Add faculty selection confirmation, meeting tracking, project reviews, and audit logs.

Revision ID: 0033_faculty_workflow_v2
Revises: 0032_add_faculty_visits
Create Date: 2026-12-28 10:15:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = "0033_faculty_workflow_v2"
down_revision = "0032_add_faculty_visits"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)

    team_cols = {c["name"] for c in inspector.get_columns("teams")}
    if "meeting_confirmed_by_student" not in team_cols:
        op.add_column(
            "teams",
            sa.Column(
                "meeting_confirmed_by_student",
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("false"),
            ),
        )
    if "meeting_confirmed_at" not in team_cols:
        op.add_column(
            "teams",
            sa.Column("meeting_confirmed_at", sa.DateTime(timezone=True), nullable=True),
        )
    if "meeting_confirmed_faculty_id" not in team_cols:
        op.add_column(
            "teams",
            sa.Column("meeting_confirmed_faculty_id", sa.Integer(), nullable=True),
        )
    if "meeting_confirmed_by_reg" not in team_cols:
        op.add_column(
            "teams",
            sa.Column("meeting_confirmed_by_reg", sa.String(length=64), nullable=True),
        )
    if "faculty_meeting_status" not in team_cols:
        op.add_column(
            "teams",
            sa.Column(
                "faculty_meeting_status",
                sa.String(length=30),
                nullable=False,
                server_default=sa.text("'AWAITING_VERIFICATION'"),
            ),
        )
    if "faculty_meeting_remarks" not in team_cols:
        op.add_column(
            "teams",
            sa.Column("faculty_meeting_remarks", sa.Text(), nullable=True),
        )
    if "faculty_meeting_date" not in team_cols:
        op.add_column(
            "teams",
            sa.Column("faculty_meeting_date", sa.Date(), nullable=True),
        )
    if "next_meeting_date" not in team_cols:
        op.add_column(
            "teams",
            sa.Column("next_meeting_date", sa.Date(), nullable=True),
        )
    if "faculty_meeting_verified_by" not in team_cols:
        op.add_column(
            "teams",
            sa.Column("faculty_meeting_verified_by", sa.Integer(), nullable=True),
        )
    if "faculty_meeting_verified_at" not in team_cols:
        op.add_column(
            "teams",
            sa.Column("faculty_meeting_verified_at", sa.DateTime(timezone=True), nullable=True),
        )

    existing_tables = set(inspector.get_table_names())

    if "faculty_selection_history" not in existing_tables:
        op.create_table(
            "faculty_selection_history",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("team_id", sa.Integer(), nullable=False),
            sa.Column("faculty_id", sa.Integer(), nullable=False),
            sa.Column("selected_by_reg", sa.String(length=64), nullable=False),
            sa.Column(
                "meeting_confirmed",
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("false"),
            ),
            sa.Column("meeting_confirmed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column(
                "approval_status",
                sa.String(length=20),
                nullable=False,
                server_default=sa.text("'PENDING'"),
            ),
            sa.Column("rejection_reason", sa.Text(), nullable=True),
            sa.Column("decided_by_faculty_id", sa.Integer(), nullable=True),
            sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("CURRENT_TIMESTAMP"),
                nullable=False,
            ),
            sa.ForeignKeyConstraint(["team_id"], ["teams.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["faculty_id"], ["faculties.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(
                ["decided_by_faculty_id"], ["faculties.id"], ondelete="SET NULL"
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            "ix_faculty_selection_history_team_id",
            "faculty_selection_history",
            ["team_id"],
            unique=False,
        )
        op.create_index(
            "ix_faculty_selection_history_faculty_id",
            "faculty_selection_history",
            ["faculty_id"],
            unique=False,
        )

    if "project_reviews" not in existing_tables:
        op.create_table(
            "project_reviews",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("team_id", sa.Integer(), nullable=False),
            sa.Column("faculty_id", sa.Integer(), nullable=False),
            sa.Column("project_title", sa.String(length=300), nullable=False),
            sa.Column("review_stage", sa.String(length=30), nullable=False),
            sa.Column("review_number", sa.Integer(), nullable=False),
            sa.Column("review_date", sa.Date(), nullable=False),
            sa.Column(
                "review_status",
                sa.String(length=30),
                nullable=False,
                server_default=sa.text("'COMPLETED'"),
            ),
            sa.Column("faculty_remarks", sa.Text(), nullable=False),
            sa.Column(
                "progress_percentage",
                sa.Integer(),
                nullable=False,
                server_default=sa.text("0"),
            ),
            sa.Column("next_review_date", sa.Date(), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("CURRENT_TIMESTAMP"),
                nullable=False,
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("CURRENT_TIMESTAMP"),
                nullable=False,
            ),
            sa.CheckConstraint(
                "progress_percentage BETWEEN 0 AND 100",
                name="ck_project_reviews_progress_pct",
            ),
            sa.ForeignKeyConstraint(["team_id"], ["teams.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["faculty_id"], ["faculties.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_project_reviews_team_id", "project_reviews", ["team_id"])
        op.create_index("ix_project_reviews_faculty_id", "project_reviews", ["faculty_id"])

    if "portal_audit_logs" not in existing_tables:
        op.create_table(
            "portal_audit_logs",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("actor_role", sa.String(length=20), nullable=False),
            sa.Column("actor_identifier", sa.String(length=120), nullable=False),
            sa.Column("action", sa.String(length=80), nullable=False),
            sa.Column("entity_type", sa.String(length=50), nullable=False),
            sa.Column("entity_id", sa.Integer(), nullable=True),
            sa.Column("team_id", sa.Integer(), nullable=True),
            sa.Column("details", sa.Text(), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("CURRENT_TIMESTAMP"),
                nullable=False,
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_portal_audit_logs_team_id", "portal_audit_logs", ["team_id"])
        op.create_index("ix_portal_audit_logs_action", "portal_audit_logs", ["action"])


def downgrade() -> None:
    # Non-destructive downgrade policy: preserve existing tables and data.
    pass
