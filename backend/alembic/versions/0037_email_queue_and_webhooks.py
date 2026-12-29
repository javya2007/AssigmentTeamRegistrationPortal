"""email_queue_and_webhooks

Revision ID: 0037_email_queue_and_webhooks
Revises: 0036_final_acceptance
Create Date: 2026-12-29 01:20:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0037_email_queue_and_webhooks"
down_revision: Union[str, Sequence[str], None] = "0036_final_acceptance"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    existing_cols = {c["name"] for c in insp.get_columns("email_logs")}

    if "student_id" not in existing_cols:
        op.add_column(
            "email_logs",
            sa.Column(
                "student_id",
                sa.Integer(),
                sa.ForeignKey("students.id", ondelete="SET NULL"),
                nullable=True,
            ),
        )
    if "notification_type" not in existing_cols:
        op.add_column(
            "email_logs",
            sa.Column(
                "notification_type",
                sa.String(length=40),
                nullable=False,
                server_default="TEAM_REGISTRATION",
            ),
        )
    if "approval_decision" not in existing_cols:
        op.add_column(
            "email_logs",
            sa.Column("approval_decision", sa.String(length=20), nullable=True),
        )
    if "idempotency_key" not in existing_cols:
        op.add_column(
            "email_logs",
            sa.Column("idempotency_key", sa.String(length=160), nullable=True),
        )
    if "payload_json" not in existing_cols:
        op.add_column(
            "email_logs",
            sa.Column("payload_json", sa.Text(), nullable=True),
        )
    if "next_retry_at" not in existing_cols:
        op.add_column(
            "email_logs",
            sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
        )
    if "max_attempts" not in existing_cols:
        op.add_column(
            "email_logs",
            sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="5"),
        )

    existing_constraints = {
        c["name"] for c in insp.get_unique_constraints("email_logs")
    }
    if "uq_email_logs_team_recipient" in existing_constraints:
        op.drop_constraint(
            "uq_email_logs_team_recipient", "email_logs", type_="unique"
        )

    existing_indexes = {i["name"] for i in insp.get_indexes("email_logs")}
    if "ix_email_logs_student_id" not in existing_indexes:
        op.create_index("ix_email_logs_student_id", "email_logs", ["student_id"])
    if "ix_email_logs_notification_type" not in existing_indexes:
        op.create_index(
            "ix_email_logs_notification_type", "email_logs", ["notification_type"]
        )
    if "ix_email_logs_idempotency_key" not in existing_indexes:
        op.create_index(
            "ix_email_logs_idempotency_key",
            "email_logs",
            ["idempotency_key"],
            unique=True,
        )
    if "ix_email_logs_team_notification" not in existing_indexes:
        op.create_index(
            "ix_email_logs_team_notification",
            "email_logs",
            ["team_id", "notification_type"],
        )
    if "ix_email_logs_status_next_retry" not in existing_indexes:
        op.create_index(
            "ix_email_logs_status_next_retry",
            "email_logs",
            ["status", "next_retry_at"],
        )

    if "email_webhook_events" not in insp.get_table_names():
        op.create_table(
            "email_webhook_events",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("svix_id", sa.String(length=120), nullable=True),
            sa.Column("event_type", sa.String(length=60), nullable=False),
            sa.Column("resend_email_id", sa.String(length=120), nullable=True),
            sa.Column(
                "email_log_id",
                sa.Integer(),
                sa.ForeignKey("email_logs.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("payload_json", sa.Text(), nullable=False),
            sa.Column("event_timestamp", sa.DateTime(timezone=True), nullable=True),
            sa.Column(
                "processed_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
        )
        op.create_index(
            "ix_email_webhook_events_svix_id",
            "email_webhook_events",
            ["svix_id"],
            unique=True,
        )
        op.create_index(
            "ix_email_webhook_events_event_type",
            "email_webhook_events",
            ["event_type"],
        )
        op.create_index(
            "ix_email_webhook_events_resend_email_id",
            "email_webhook_events",
            ["resend_email_id"],
        )
        op.create_index(
            "ix_email_webhook_events_email_log_id",
            "email_webhook_events",
            ["email_log_id"],
        )


def downgrade() -> None:
    op.drop_table("email_webhook_events")
    op.drop_index("ix_email_logs_status_next_retry", table_name="email_logs")
    op.drop_index("ix_email_logs_team_notification", table_name="email_logs")
    op.drop_index("ix_email_logs_idempotency_key", table_name="email_logs")
    op.drop_index("ix_email_logs_notification_type", table_name="email_logs")
    op.drop_index("ix_email_logs_student_id", table_name="email_logs")
    op.drop_column("email_logs", "max_attempts")
    op.drop_column("email_logs", "next_retry_at")
    op.drop_column("email_logs", "payload_json")
    op.drop_column("email_logs", "idempotency_key")
    op.drop_column("email_logs", "approval_decision")
    op.drop_column("email_logs", "notification_type")
    op.drop_column("email_logs", "student_id")
