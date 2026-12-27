from sqlalchemy import func
from sqlalchemy.orm import Session

from app.cache import cache_clear
from app.config import get_settings
from app.database import SessionLocal
from app.models import Admin, FacultyAccount, PortalServerConfig, TeamCounter
from app.security import hash_secret
from app.services.validation import TEAM_BATCH_COUNTER_KEY, TEAM_BATCH_PREFIX, is_valid_email

settings = get_settings()


def ensure_seed_data(db: Session) -> None:
    """Idempotently seed team counters and the initial administrator account."""
    for group_name, prefix in (
        (TEAM_BATCH_COUNTER_KEY, TEAM_BATCH_PREFIX),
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
        existing_test_faculty = (
            db.query(FacultyAccount)
            .filter(func.lower(FacultyAccount.username) == test_fac_email)
            .first()
        )
        if existing_test_faculty is None:
            test_pw = (
                settings.TEST_FACULTY_PASSWORD.strip()
                or settings.DEFAULT_FACULTY_INITIAL_PASSWORD
            )
            db.add(
                FacultyAccount(
                    faculty_id=None,
                    faculty_name=(settings.TEST_FACULTY_NAME or "Faculty Test User").strip(),
                    username=test_fac_email,
                    password_hash=hash_secret(test_pw),
                    role="faculty",
                    is_active=True,
                    must_change_password=True,
                )
            )

    db.commit()


if __name__ == "__main__":
    with SessionLocal() as session:
        ensure_seed_data(session)
        print("Database seed completed successfully.")
