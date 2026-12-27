"""Add faculty_visits table for GPS photo upload and visit tracking.

Revision ID: 0032_add_faculty_visits
Revises: 0031_add_weekly_activities
Create Date: 2026-12-27 23:35:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0032_add_faculty_visits"
down_revision = "0031_add_weekly_activities"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "faculty_visits" in set(insp.get_table_names()):
        return

    op.create_table(
        "faculty_visits",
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
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=50), nullable=False),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False),
        sa.Column("image_data", sa.LargeBinary(), nullable=False),
        sa.Column("device_latitude", sa.Numeric(10, 7), nullable=True),
        sa.Column("device_longitude", sa.Numeric(10, 7), nullable=True),
        sa.Column(
            "gps_status",
            sa.String(length=30),
            nullable=False,
            server_default="UNAVAILABLE",
        ),
        sa.Column("exif_latitude", sa.Numeric(10, 7), nullable=True),
        sa.Column("exif_longitude", sa.Numeric(10, 7), nullable=True),
        sa.Column("exif_captured_at", sa.String(length=64), nullable=True),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.Column(
            "uploaded_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "gps_status IN ('DEVICE_PROVIDED', 'EXIF_ONLY', 'DENIED', 'UNAVAILABLE')",
            name="ck_faculty_visits_gps_status",
        ),
    )
    op.create_index("ix_faculty_visits_faculty_id", "faculty_visits", ["faculty_id"])
    op.create_index("ix_faculty_visits_team_id", "faculty_visits", ["team_id"])
    op.create_index("ix_faculty_visits_uploaded_at", "faculty_visits", ["uploaded_at"])


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "faculty_visits" in set(insp.get_table_names()):
        op.drop_table("faculty_visits")
