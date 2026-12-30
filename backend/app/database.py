from collections.abc import Generator
import logging
import time

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings

settings = get_settings()

REQUIRED_TABLES = (
    "students",
    "teams",
    "team_members",
    "team_counters",
    "admins",
    "terms_acceptance",
    "faculties",
    "faculty_subject_allocations",
    "faculty_team_allocations",
    "allocation_history",
    "faculty_audit_logs",
    "student_import_logs",
)

engine = create_engine(
    settings.sqlalchemy_database_url,
    connect_args=settings.sqlalchemy_connect_args,
    pool_pre_ping=True,
    pool_size=settings.DB_POOL_SIZE,
    max_overflow=settings.DB_MAX_OVERFLOW,
    pool_timeout=settings.DB_POOL_TIMEOUT,
    pool_recycle=settings.DB_POOL_RECYCLE,
    future=True,
)


@event.listens_for(engine, "connect")
def _configure_pg_connection(dbapi_connection, _connection_record) -> None:
    if engine.dialect.name == "postgresql":
        cursor = dbapi_connection.cursor()
        try:
            if settings.DB_STATEMENT_TIMEOUT_MS > 0:
                cursor.execute(
                    f"SET statement_timeout = {int(settings.DB_STATEMENT_TIMEOUT_MS)}"
                )
            cursor.execute("SET idle_in_transaction_session_timeout = 15000")
        finally:
            cursor.close()

SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
    class_=Session,
)


class Base(DeclarativeBase):
    pass


def import_all_models() -> None:
    """Ensure all SQLAlchemy models are registered on Base.metadata."""
    import app.models  # noqa: F401


def ensure_email_schema(target_engine=None) -> None:
    """Idempotently create email tables if missing and add any missing Resend/email columns."""
    eng = target_engine or engine
    import_all_models()
    from app.models import EmailLog, EmailWebhookEvent, SystemEmailSetting

    try:
        with eng.begin() as conn:
            Base.metadata.create_all(
                bind=conn,
                tables=[EmailLog.__table__, EmailWebhookEvent.__table__, SystemEmailSetting.__table__],
                checkfirst=True,
            )
            insp = inspect(conn)
            tables = set(insp.get_table_names())
            if "email_logs" in tables:
                existing_email_cols = {c["name"] for c in insp.get_columns("email_logs")}
                email_col_ddls = {
                    "primary_provider": "VARCHAR(20) NOT NULL DEFAULT 'RESEND'",
                    "fallback_provider": "VARCHAR(20)",
                    "provider_used": "VARCHAR(20)",
                    "provider_message_id": "VARCHAR(120)",
                    "delivered_at": "TIMESTAMP WITH TIME ZONE" if eng.dialect.name == "postgresql" else "DATETIME",
                    "last_webhook_event_id": "VARCHAR(120)",
                    "last_webhook_event_type": "VARCHAR(50)",
                    "last_webhook_at": "TIMESTAMP WITH TIME ZONE" if eng.dialect.name == "postgresql" else "DATETIME",
                    "student_id": "INTEGER REFERENCES students(id) ON DELETE SET NULL",
                    "notification_type": "VARCHAR(40) NOT NULL DEFAULT 'TEAM_REGISTRATION'",
                    "approval_decision": "VARCHAR(20)",
                    "idempotency_key": "VARCHAR(160)",
                    "payload_json": "TEXT",
                    "next_retry_at": "TIMESTAMP WITH TIME ZONE" if eng.dialect.name == "postgresql" else "DATETIME",
                    "max_attempts": "INTEGER NOT NULL DEFAULT 5",
                    "faculty_id": "INTEGER REFERENCES faculties(id) ON DELETE SET NULL",
                    "recipient_role": "VARCHAR(20) NOT NULL DEFAULT 'STUDENT'",
                    "academic_year": "VARCHAR(30)",
                    "team_size": "INTEGER",
                    "event_id": "VARCHAR(120)",
                }
                for col_name, ddl in email_col_ddls.items():
                    if col_name not in existing_email_cols:
                        conn.execute(text(f"ALTER TABLE email_logs ADD COLUMN {col_name} {ddl}"))

                if eng.dialect.name == "postgresql":
                    for nullable_col in ("team_id", "team_member_id"):
                        is_nullable = conn.execute(
                            text(
                                "SELECT is_nullable FROM information_schema.columns "
                                "WHERE table_name = 'email_logs' AND column_name = :col"
                            ),
                            {"col": nullable_col},
                        ).scalar()
                        if is_nullable == "NO":
                            conn.execute(
                                text(f"ALTER TABLE email_logs ALTER COLUMN {nullable_col} DROP NOT NULL")
                            )
                    ck_def = conn.execute(
                        text(
                            "SELECT pg_get_constraintdef(c.oid) "
                            "FROM pg_constraint c "
                            "JOIN pg_class t ON c.conrelid = t.oid "
                            "WHERE t.relname = 'email_logs' AND c.conname = 'ck_email_logs_status'"
                        )
                    ).scalar()
                    if ck_def is None or any(
                        s not in ck_def for s in ("SENDING", "ACCEPTED", "DELIVERED", "CANCELLED")
                    ):
                        if ck_def is not None:
                            conn.execute(
                                text(
                                    "ALTER TABLE email_logs DROP CONSTRAINT ck_email_logs_status"
                                )
                            )
                        conn.execute(
                            text(
                                "ALTER TABLE email_logs ADD CONSTRAINT ck_email_logs_status "
                                "CHECK (status IN ('PENDING', 'SENDING', 'ACCEPTED', 'DELIVERED', 'SENT', 'FAILED', 'CANCELLED'))"
                            )
                        )

            if "system_settings" in tables:
                existing_settings_cols = {
                    c["name"] for c in insp.get_columns("system_settings")
                }
                settings_col_ddls = {
                    "sender_email": "VARCHAR(255)",
                    "sender_name": "VARCHAR(255)",
                    "reply_to_email": "VARCHAR(255)",
                    "resend_api_key_encrypted": "TEXT",
                    "config_status": "VARCHAR(30) NOT NULL DEFAULT 'UNCONFIGURED'",
                }
                for col_name, ddl in settings_col_ddls.items():
                    if col_name not in existing_settings_cols:
                        conn.execute(
                            text(f"ALTER TABLE system_settings ADD COLUMN {col_name} {ddl}")
                        )
    except Exception:
        logging.getLogger(__name__).exception("ensure_email_schema check failed")


def ensure_faculty_auth_schema(target_engine=None) -> None:
    """Idempotently create the faculty authentication table if missing."""
    eng = target_engine or engine
    import_all_models()
    from app.models import FacultyAccount

    try:
        with eng.begin() as conn:
            Base.metadata.create_all(
                bind=conn,
                tables=[FacultyAccount.__table__],
                checkfirst=True,
            )
    except Exception:
        logging.getLogger(__name__).exception("ensure_faculty_auth_schema check failed")


def ensure_student_batch_schema(target_engine=None) -> None:
    """Idempotently add academic_year, semester, and credits columns to students if missing."""
    eng = target_engine or engine
    import_all_models()

    try:
        with eng.begin() as conn:
            insp = inspect(conn)
            tables = set(insp.get_table_names())
            if "students" in tables:
                existing_cols = {c["name"] for c in insp.get_columns("students")}
                col_ddls = {
                    "credits": "NUMERIC(6, 2)",
                    "academic_year": "VARCHAR(20)",
                    "semester": "VARCHAR(20)",
                }
                for col_name, ddl in col_ddls.items():
                    if col_name not in existing_cols:
                        conn.execute(text(f"ALTER TABLE students ADD COLUMN {col_name} {ddl}"))
    except Exception:
        logging.getLogger(__name__).exception("ensure_student_batch_schema check failed")


def ensure_faculty_evaluation_schema(target_engine=None) -> None:
    """Idempotently create the team_evaluations table if missing."""
    eng = target_engine or engine
    import_all_models()
    from app.models import TeamEvaluation

    try:
        with eng.begin() as conn:
            Base.metadata.create_all(
                bind=conn,
                tables=[TeamEvaluation.__table__],
                checkfirst=True,
            )
    except Exception:
        logging.getLogger(__name__).exception("ensure_faculty_evaluation_schema check failed")


def ensure_faculty_capacity_schema(target_engine=None) -> None:
    """Idempotently add year-wise student capacity columns to faculties if missing."""
    eng = target_engine or engine
    import_all_models()

    try:
        with eng.begin() as conn:
            insp = inspect(conn)
            if "faculties" in set(insp.get_table_names()):
                existing_cols = {c["name"] for c in insp.get_columns("faculties")}
                col_ddls = {
                    "ii_year_capacity": "INTEGER",
                    "iii_year_capacity": "INTEGER",
                    "is_eligible_for_selection": "BOOLEAN NOT NULL DEFAULT true",
                    "assisting_faculty_note": "VARCHAR(255)",
                }
                for col_name, ddl in col_ddls.items():
                    if col_name not in existing_cols:
                        conn.execute(text(f"ALTER TABLE faculties ADD COLUMN {col_name} {ddl}"))
                if "final_accepted_at" in existing_cols and "is_eligible_for_selection" in existing_cols:
                    conn.execute(
                        text(
                            "UPDATE faculties "
                            "SET is_eligible_for_selection = FALSE "
                            "WHERE final_accepted_at IS NOT NULL "
                            "AND is_eligible_for_selection = TRUE"
                        )
                    )
    except Exception:
        logging.getLogger(__name__).exception("ensure_faculty_capacity_schema check failed")


def ensure_team_approval_schema(target_engine=None) -> None:
    """Idempotently add approval workflow columns to teams if missing."""
    eng = target_engine or engine
    import_all_models()

    try:
        with eng.begin() as conn:
            insp = inspect(conn)
            if "teams" in set(insp.get_table_names()):
                existing_cols = {c["name"] for c in insp.get_columns("teams")}
                ts_type = "TIMESTAMP WITH TIME ZONE" if eng.dialect.name == "postgresql" else "DATETIME"
                col_ddls = {
                    "approval_status": "VARCHAR(20) NOT NULL DEFAULT 'PENDING'",
                    "approved_by": "INTEGER",
                    "approved_at": ts_type,
                    "rejected_by": "INTEGER",
                    "rejected_at": ts_type,
                    "rejection_reason": "TEXT",
                }
                for col_name, ddl in col_ddls.items():
                    if col_name not in existing_cols:
                        conn.execute(text(f"ALTER TABLE teams ADD COLUMN {col_name} {ddl}"))
    except Exception:
        logging.getLogger(__name__).exception("ensure_team_approval_schema check failed")


def ensure_team_contact_audit_schema(target_engine=None) -> None:
    """Idempotently add updated_at and updated_by columns to teams if missing."""
    eng = target_engine or engine
    import_all_models()

    try:
        with eng.begin() as conn:
            insp = inspect(conn)
            if "teams" in set(insp.get_table_names()):
                existing_cols = {c["name"] for c in insp.get_columns("teams")}
                ts_type = "TIMESTAMP WITH TIME ZONE" if eng.dialect.name == "postgresql" else "DATETIME"
                if "updated_at" not in existing_cols:
                    conn.execute(text(f"ALTER TABLE teams ADD COLUMN updated_at {ts_type}"))
                if "updated_by" not in existing_cols:
                    conn.execute(text("ALTER TABLE teams ADD COLUMN updated_by VARCHAR(64)"))
    except Exception:
        logging.getLogger(__name__).exception("ensure_team_contact_audit_schema check failed")


def ensure_project_title_schema(target_engine=None) -> None:
    """Idempotently create project_title_submissions table if missing."""
    eng = target_engine or engine
    import_all_models()
    from app.models import ProjectTitleSubmission

    try:
        with eng.begin() as conn:
            Base.metadata.create_all(
                bind=conn,
                tables=[ProjectTitleSubmission.__table__],
                checkfirst=True,
            )
    except Exception:
        logging.getLogger(__name__).exception("ensure_project_title_schema check failed")


def ensure_weekly_activities_schema(target_engine=None) -> None:
    """Idempotently create weekly_activities and weekly_progress tables if missing."""
    eng = target_engine or engine
    import_all_models()
    from app.models import WeeklyActivity, WeeklyProgress

    try:
        with eng.begin() as conn:
            Base.metadata.create_all(
                bind=conn,
                tables=[WeeklyActivity.__table__, WeeklyProgress.__table__],
                checkfirst=True,
            )
    except Exception:
        logging.getLogger(__name__).exception("ensure_weekly_activities_schema check failed")


def ensure_faculty_visits_schema(target_engine=None) -> None:
    """Idempotently create faculty_visits table if missing."""
    eng = target_engine or engine
    import_all_models()
    from app.models import FacultyVisit

    try:
        with eng.begin() as conn:
            Base.metadata.create_all(
                bind=conn,
                tables=[FacultyVisit.__table__],
                checkfirst=True,
            )
    except Exception:
        logging.getLogger(__name__).exception("ensure_faculty_visits_schema check failed")


def ensure_faculty_workflow_v2_schema(target_engine=None) -> None:
    """Idempotently add team meeting/confirmation columns and v2 tables."""
    eng = target_engine or engine
    import_all_models()
    from app.models import FacultySelectionHistory, PortalAuditLog, ProjectReview

    try:
        with eng.begin() as conn:
            insp = inspect(conn)
            team_cols = {c["name"] for c in insp.get_columns("teams")}
            col_ddl = [
                ("meeting_confirmed_by_student", "BOOLEAN NOT NULL DEFAULT false"),
                ("meeting_confirmed_at", "TIMESTAMP WITH TIME ZONE"),
                ("meeting_confirmed_faculty_id", "INTEGER"),
                ("meeting_confirmed_by_reg", "VARCHAR(64)"),
                (
                    "faculty_meeting_status",
                    "VARCHAR(30) NOT NULL DEFAULT 'AWAITING_VERIFICATION'",
                ),
                ("faculty_meeting_remarks", "TEXT"),
                ("faculty_meeting_date", "DATE"),
                ("next_meeting_date", "DATE"),
                ("faculty_meeting_verified_by", "INTEGER"),
                ("faculty_meeting_verified_at", "TIMESTAMP WITH TIME ZONE"),
            ]
            for col_name, ddl in col_ddl:
                if col_name not in team_cols:
                    conn.execute(text(f"ALTER TABLE teams ADD COLUMN {col_name} {ddl}"))

            Base.metadata.create_all(
                bind=conn,
                tables=[
                    FacultySelectionHistory.__table__,
                    ProjectReview.__table__,
                    PortalAuditLog.__table__,
                ],
                checkfirst=True,
            )
            if "allocation_version" not in team_cols:
                conn.execute(
                    text("ALTER TABLE teams ADD COLUMN allocation_version INTEGER NOT NULL DEFAULT 1")
                )
            hist_cols = {c["name"] for c in insp.get_columns("faculty_selection_history")}
            if "is_active" not in hist_cols:
                conn.execute(
                    text("ALTER TABLE faculty_selection_history ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT true")
                )
            if "cleared_by" not in hist_cols:
                conn.execute(
                    text("ALTER TABLE faculty_selection_history ADD COLUMN cleared_by VARCHAR(120)")
                )
            if "cleared_at" not in hist_cols:
                conn.execute(
                    text("ALTER TABLE faculty_selection_history ADD COLUMN cleared_at TIMESTAMP WITH TIME ZONE")
                )
            pts_cols = {c["name"] for c in insp.get_columns("project_title_submissions")}
            if "allocation_version" not in pts_cols:
                conn.execute(
                    text("ALTER TABLE project_title_submissions ADD COLUMN allocation_version INTEGER NOT NULL DEFAULT 1")
                )
            pr_cols = {c["name"] for c in insp.get_columns("project_reviews")}
            if "allocation_version" not in pr_cols:
                conn.execute(
                    text("ALTER TABLE project_reviews ADD COLUMN allocation_version INTEGER NOT NULL DEFAULT 1")
                )
            from app.models import WeeklyActivityAttachment

            act_cols = {c["name"] for c in insp.get_columns("weekly_activities")}
            for cname, ctype in [
                ("requirements", "TEXT"),
                ("reference_links", "TEXT"),
                ("instructions", "TEXT"),
                ("is_locked", "BOOLEAN NOT NULL DEFAULT false"),
                ("review_status", "VARCHAR(30)"),
                ("faculty_remarks", "TEXT"),
                ("reviewed_by_faculty_id", "INTEGER"),
                ("reviewed_at", "TIMESTAMP WITH TIME ZONE"),
            ]:
                if cname not in act_cols:
                    conn.execute(text(f"ALTER TABLE weekly_activities ADD COLUMN {cname} {ctype}"))

            prog_cols = {c["name"] for c in insp.get_columns("weekly_progress")}
            for cname, ctype in [
                ("work_completed", "TEXT"),
                ("challenges_faced", "TEXT"),
                ("github_url", "VARCHAR(500)"),
                ("deployment_url", "VARCHAR(500)"),
                ("faculty_remarks", "TEXT"),
                ("reviewed_by_faculty_id", "INTEGER"),
                ("reviewed_at", "TIMESTAMP WITH TIME ZONE"),
            ]:
                if cname not in prog_cols:
                    conn.execute(text(f"ALTER TABLE weekly_progress ADD COLUMN {cname} {ctype}"))

            Base.metadata.create_all(
                bind=conn,
                tables=[WeeklyActivityAttachment.__table__],
                checkfirst=True,
            )
    except Exception:
        logging.getLogger(__name__).exception("ensure_faculty_workflow_v2_schema check failed")


_SCHEMA_CHECK_TTL_SECONDS = 30.0
_last_schema_ok_at: float = 0.0
_last_schema_missing: list[str] = list(REQUIRED_TABLES)


def verify_database_connection() -> dict:
    """Check PostgreSQL connectivity (live SELECT 1) and required tables without exposing credentials."""
    global _last_schema_ok_at, _last_schema_missing
    import_all_models()
    target = settings.safe_database_target
    now = time.monotonic()
    need_schema_check = (now - _last_schema_ok_at) >= _SCHEMA_CHECK_TTL_SECONDS or bool(
        _last_schema_missing
    )
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            if need_schema_check:
                if engine.dialect.name == "sqlite":
                    rows = conn.execute(
                        text("SELECT name FROM sqlite_master WHERE type='table'")
                    ).fetchall()
                else:
                    rows = conn.execute(
                        text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
                    ).fetchall()
                existing_tables = {row[0] for row in rows}
                _last_schema_missing = [
                    t for t in REQUIRED_TABLES if t not in existing_tables
                ]
                _last_schema_ok_at = now if not _last_schema_missing else 0.0
            missing = list(_last_schema_missing)
    except Exception as exc:
        msg = str(exc)
        if "10061" in msg or "Connection refused" in msg or "Can't create a connection" in msg:
            hint = (
                f"Cannot reach PostgreSQL at {target}. "
                "Verify PostgreSQL is running and backend/.env DATABASE_URL host/port are correct."
            )
        elif "3D000" in msg or "does not exist" in msg:
            hint = f"Target PostgreSQL database at {target} does not exist. Create it before running migrations."
        elif "28P01" in msg or "password authentication failed" in msg:
            hint = f"PostgreSQL authentication failed for {target}. Check username/password in backend/.env."
        else:
            hint = f"Database connection failed for {target}: {type(exc).__name__}"
        return {
            "connected": False,
            "target": target,
            "missing_tables": list(REQUIRED_TABLES),
            "message": hint,
        }

    if missing:
        return {
            "connected": True,
            "target": target,
            "missing_tables": missing,
            "message": (
                f"Connected to PostgreSQL at {target}, but missing tables: {', '.join(missing)}. "
                "Run 'python -m alembic upgrade head' in backend/."
            ),
        }

    return {
        "connected": True,
        "target": target,
        "missing_tables": [],
        "message": f"Connected to PostgreSQL at {target}; all required tables verified.",
    }


def ensure_performance_indexes(target_engine=None) -> None:
    """Idempotently create helpful B-tree indexes for hot PostgreSQL queries."""
    eng = target_engine or engine
    if eng.dialect.name != "postgresql":
        return
    ddl_statements = (
        "CREATE INDEX IF NOT EXISTS ix_teams_approval_status ON teams (approval_status)",
        "CREATE INDEX IF NOT EXISTS ix_teams_final_accepted_at ON teams (final_accepted_at)",
        "CREATE INDEX IF NOT EXISTS ix_teams_is_final_accepted_approval ON teams (is_final_accepted, approval_status)",
        "CREATE INDEX IF NOT EXISTS ix_students_year ON students (year)",
        "CREATE INDEX IF NOT EXISTS ix_faculty_team_allocations_faculty_id ON faculty_team_allocations (faculty_id)",
        "CREATE INDEX IF NOT EXISTS ix_email_logs_status_type_retry ON email_logs (status, notification_type, next_retry_at)",
        "CREATE INDEX IF NOT EXISTS ix_email_logs_created_at_desc ON email_logs (created_at DESC)",
        "CREATE INDEX IF NOT EXISTS ix_faculties_eligible_status ON faculties (is_eligible_for_selection, status, final_accepted_at)",
        "CREATE INDEX IF NOT EXISTS ix_team_members_team_id_order ON team_members (team_id, member_order)",
    )
    try:
        with eng.begin() as conn:
            for ddl in ddl_statements:
                conn.execute(text(ddl))
    except Exception:
        logging.getLogger(__name__).exception("ensure_performance_indexes check failed")


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def dispose_engine() -> None:
    engine.dispose()


def get_pool_status() -> dict[str, int]:
    pool = engine.pool
    try:
        return {
            "pool_size": int(pool.size()),
            "checked_in": int(pool.checkedin()),
            "checked_out": int(pool.checkedout()),
            "overflow": int(pool.overflow()),
        }
    except Exception:
        return {"pool_size": 0, "checked_in": 0, "checked_out": 0, "overflow": 0}
