"""final_acceptance_count_validation

Revision ID: 0036_final_acceptance_count_validation
Revises: 0035_weekly_activities_v2
Create Date: 2026-12-28 22:15:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0036_final_acceptance"
down_revision: Union[str, Sequence[str], None] = "0035_weekly_activities_v2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "teams",
        sa.Column(
            "is_final_accepted",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "teams",
        sa.Column("final_accepted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "teams",
        sa.Column(
            "final_accepted_by",
            sa.Integer(),
            sa.ForeignKey("faculties.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "faculties",
        sa.Column("final_accepted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "faculties",
        sa.Column(
            "final_accepted_by",
            sa.Integer(),
            sa.ForeignKey("faculty.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("faculties", "final_accepted_by")
    op.drop_column("faculties", "final_accepted_at")
    op.drop_column("teams", "final_accepted_by")
    op.drop_column("teams", "final_accepted_at")
    op.drop_column("teams", "is_final_accepted")
