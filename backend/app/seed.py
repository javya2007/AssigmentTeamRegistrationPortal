from sqlalchemy import func
from sqlalchemy.orm import Session

from app.cache import cache_clear
from app.config import get_settings
from app.database import SessionLocal
from app.models import Admin, FacultyAccount, PortalServerConfig, TeamCounter
from app.security import hash_secret
from app.services.validation import (
    SECOND_YEAR_BATCH_PREFIX,
    TEAM_BATCH_COUNTER_KEY,
    TEAM_BATCH_PREFIX,
    is_valid_email,
)

settings = get_settings()


def ensure_seed_data(db: Session) -> None:
    """Idempotently seed team counters and the initial administrator account."""
    for group_name, prefix in (
        (TEAM_BATCH_COUNTER_KEY, TEAM_BATCH_PREFIX),
        (SECOND_YEAR_BATCH_PREFIX, SECOND_YEAR_BATCH_PREFIX),
        ("Group A", "GA"),
        ("Group B", "GB"),
    ):
        counter = (
            db.query(TeamCounter)
            .filter(TeamCounter.group_name == group_name)
            .first()
        )
        if counter is None:
            db.add(
                TeamCounter(group_name=group_name, prefix=prefix, last_number=0)
            )

    existing_admin = (
        db.query(Admin)
        .filter(Admin.username == settings.DEFAULT_ADMIN_USERNAME)
        .first()
    )
    if existing_admin is None:
        db.add(
            Admin(
                username=settings.DEFAULT_ADMIN_USERNAME,
                email=settings.DEFAULT_ADMIN_EMAIL,
                full_name=settings.DEFAULT_ADMIN_FULL_NAME,
                password_hash=hash_secret(settings.DEFAULT_ADMIN_PASSWORD),
                is_active=True,
            )
        )

    portal_cfg = db.query(PortalServerConfig).filter(PortalServerConfig.id == 1).first()
    if portal_cfg is None:
        cache_clear()
    if portal_cfg is None:
        db.add(
            PortalServerConfig(
                id=1,
                portal_status="RUNNING",
            )
        )

    test_fac_email = (settings.TEST_FACULTY_EMAIL or "").strip().lower()
    if test_fac_email and is_valid_email(test_fac_email) and test_fac_email.endswith("@rgmcet.edu.in"):
        from app.models import Faculty

        existing_test_faculty = (
            db.query(FacultyAccount)
            .filter(func.lower(FacultyAccount.username) == test_fac_email)
            .first()
        )
        matched_faculty_id = None
        test_name = (settings.TEST_FACULTY_NAME or "Faculty Test User").strip()
        fac_match = (
            db.query(Faculty)
            .filter(func.lower(Faculty.name) == test_name.lower())
            .first()
        )
        if fac_match is not None:
            owner = (
                db.query(FacultyAccount)
                .filter(FacultyAccount.faculty_id == fac_match.id)
                .first()
            )
            if owner is None:
                matched_faculty_id = fac_match.id

        if existing_test_faculty is None:
            test_pw = (
                settings.TEST_FACULTY_PASSWORD.strip()
                or settings.DEFAULT_FACULTY_INITIAL_PASSWORD
            )
            db.add(
                FacultyAccount(
                    faculty_id=matched_faculty_id,
                    faculty_name=fac_match.name if matched_faculty_id and fac_match else test_name,
                    username=test_fac_email,
                    password_hash=hash_secret(test_pw),
                    role="faculty",
                    is_active=True,
                    must_change_password=True,
                )
            )
        elif existing_test_faculty.faculty_id is None and matched_faculty_id is not None:
            existing_test_faculty.faculty_id = matched_faculty_id
            if fac_match is not None:
                existing_test_faculty.faculty_name = fac_match.name

    db.commit()


if __name__ == "__main__":
    with SessionLocal() as session:
        ensure_seed_data(session)
        print("Database seed completed successfully.")
