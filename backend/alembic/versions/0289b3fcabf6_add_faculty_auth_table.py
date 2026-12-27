"""add_faculty_auth_table

Revision ID: 0289b3fcabf6
Revises: 0024_sync_email_logs_status_ck
Create Date: 2026-12-26 23:04:59.290976
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0289b3fcabf6"
down_revision: Union[str, Sequence[str], None] = "0024_sync_email_logs_status_ck"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if not insp.has_table("faculty"):
        op.create_table(
            "faculty",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("faculty_id", sa.Integer(), nullable=True),
            sa.Column("faculty_name", sa.String(length=150), nullable=False),
            sa.Column("username", sa.String(length=255), nullable=False),
            sa.Column("password_hash", sa.String(length=255), nullable=False),
            sa.Column(
                "role",
                sa.String(length=20),
                server_default=sa.text("'faculty'"),
                nullable=False,
            ),
            sa.Column(
                "is_active",
                sa.Boolean(),
                server_default=sa.text("true"),
                nullable=False,
            ),
            sa.Column(
                "must_change_password",
                sa.Boolean(),
                server_default=sa.text("true"),
                nullable=False,
            ),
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
                "lower(username) LIKE '%@rgmcet.edu.in'",
                name="ck_faculty_username_domain",
            ),
            sa.CheckConstraint("role = 'faculty'", name="ck_faculty_role"),
            sa.ForeignKeyConstraint(
                ["faculty_id"], ["faculties.id"], ondelete="SET NULL"
            ),
            sa.PrimaryKeyConstraint("id"),
        )

    existing_faculty_indexes = (
        {idx["name"] for idx in insp.get_indexes("faculty")}
        if insp.has_table("faculty")
        else set()
    )
    if "ix_faculty_faculty_id" not in existing_faculty_indexes:
        op.create_index(
            "ix_faculty_faculty_id", "faculty", ["faculty_id"], unique=True
        )
    if "ix_faculty_id" not in existing_faculty_indexes:
        op.create_index("ix_faculty_id", "faculty", ["id"], unique=False)
    if "ix_faculty_username" not in existing_faculty_indexes:
        op.create_index(
            "ix_faculty_username", "faculty", ["username"], unique=True
        )

    if insp.has_table("team_clear_audit_logs"):
        existing_tc_indexes = {
            idx["name"] for idx in insp.get_indexes("team_clear_audit_logs")
        }
        if "ix_team_clear_audit_logs_id" not in existing_tc_indexes:
            op.create_index(
                "ix_team_clear_audit_logs_id",
                "team_clear_audit_logs",
                ["id"],
                unique=False,
            )


def downgrade() -> None:
    # Non-destructive: preserve faculty authentication records and existing tables.
    pass
