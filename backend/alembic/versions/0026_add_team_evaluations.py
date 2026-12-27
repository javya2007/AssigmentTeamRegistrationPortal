"""Add team_evaluations table for faculty assignment evaluation.

Revision ID: 0026_add_team_evaluations
Revises: 0025_sync_student_batch_cols
Create Date: 2026-12-27 13:05:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0026_add_team_evaluations"
down_revision: Union[str, Sequence[str], None] = "0025_sync_student_batch_cols"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("team_evaluations"):
        op.create_table(
            "team_evaluations",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("team_id", sa.Integer(), nullable=False),
            sa.Column("faculty_id", sa.Integer(), nullable=True),
            sa.Column(
                "assignment_status",
                sa.String(length=30),
                server_default=sa.text("'SUBMITTED'"),
                nullable=False,
            ),
            sa.Column("project_title", sa.String(length=200), nullable=True),
            sa.Column("submission_url", sa.String(length=500), nullable=True),
            sa.Column("evaluation_marks", sa.Numeric(precision=5, scale=2), nullable=True),
            sa.Column("evaluation_remarks", sa.Text(), nullable=True),
            sa.Column("evaluated_by", sa.String(length=255), nullable=True),
            sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=False,
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=False,
            ),
            sa.CheckConstraint(
                "assignment_status IN ('NOT_SUBMITTED', 'SUBMITTED', 'UNDER_REVIEW', 'NEEDS_REVISION', 'APPROVED')",
                name="ck_team_evaluations_status",
            ),
            sa.CheckConstraint(
                "evaluation_marks IS NULL OR (evaluation_marks >= 0 AND evaluation_marks <= 100)",
                name="ck_team_evaluations_marks",
            ),
            sa.ForeignKeyConstraint(["faculty_id"], ["faculties.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["team_id"], ["teams.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("team_id"),
        )
        op.create_index("ix_team_evaluations_id", "team_evaluations", ["id"], unique=False)
        op.create_index("ix_team_evaluations_team_id", "team_evaluations", ["team_id"], unique=True)
        op.create_index("ix_team_evaluations_faculty_id", "team_evaluations", ["faculty_id"], unique=False)


def downgrade() -> None:
    pass
