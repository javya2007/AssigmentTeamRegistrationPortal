"""Add project_title_submissions table for project title review workflow.

Revision ID: 0030_add_project_title_workflow
Revises: 0029_add_team_contact_audit_cols
Create Date: 2026-12-27 23:15:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0030_add_project_title_workflow"
down_revision = "0029_add_team_contact_audit_cols"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "project_title_submissions" in set(insp.get_table_names()):
        return

    op.create_table(
        "project_title_submissions",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column(
            "team_id",
            sa.Integer(),
            sa.ForeignKey("teams.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "status",
            sa.String(length=30),
            nullable=False,
            server_default="PENDING_REVIEW",
        ),
        sa.Column("submitted_by", sa.String(length=64), nullable=False),
        sa.Column(
            "submitted_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "reviewed_by_faculty_id",
            sa.Integer(),
            sa.ForeignKey("faculties.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("faculty_suggestions", sa.Text(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('PENDING_REVIEW', 'APPROVED', 'REJECTED', 'RESUBMITTED')",
            name="ck_project_title_submissions_status",
        ),
    )
    op.create_index(
        "ix_project_title_submissions_team_id",
        "project_title_submissions",
        ["team_id"],
    )
    op.create_index(
        "ix_project_title_submissions_status",
        "project_title_submissions",
        ["status"],
    )
    op.create_index(
        "ix_project_title_submissions_faculty_id",
        "project_title_submissions",
        ["reviewed_by_faculty_id"],
    )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "project_title_submissions" in set(insp.get_table_names()):
        op.drop_table("project_title_submissions")
