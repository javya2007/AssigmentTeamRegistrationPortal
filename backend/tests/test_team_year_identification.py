from datetime import date

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import get_settings
from app.database import Base, get_db
from app.main import app
from app.models import Faculty, FacultyTeamAllocation, Student, Team, TeamMember
from app.seed import ensure_seed_data
from app.security import hash_secret
from app.services.validation import resolve_team_academic_year


@pytest.mark.parametrize(
    ("team_number", "expected_year", "expected_known"),
    [
        ("24CSE001", "Third Year", True),
        ("24CSE002", "Third Year", True),
        ("25CSE001", "Second Year", True),
        ("25CSE002", "Second Year", True),
        ("26CSE001", "Unclassified", False),
        ("23CSE010", "Unclassified", False),
        ("INVALID", "Unclassified", False),
    ],
)
def test_resolve_team_academic_year_rules(
    team_number: str, expected_year: str, expected_known: bool
):
    year, is_known, note = resolve_team_academic_year(team_number)
    assert year == expected_year
    assert is_known is expected_known
    if not expected_known:
        assert note is not None and "mapping" in note.lower()
    else:
        assert note is None


def test_team_academic_year_across_student_faculty_and_admin_apis():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(
        bind=engine, autocommit=False, autoflush=False, expire_on_commit=False
    )

    with TestingSessionLocal() as db:
        ensure_seed_data(db)
        s1 = Student(
            registration_number="25091A0501",
            name="Second Year Leader",
            date_of_birth=date(2006, 5, 10),
            password_hash=hash_secret("10/05/2006"),
            gender="Male",
            section="A1",
            year="II Year",
        )
        s2 = Student(
            registration_number="25091A0502",
            name="Second Year Member",
            date_of_birth=date(2006, 6, 10),
            password_hash=hash_secret("10/06/2006"),
            gender="Female",
            section="A1",
            year="II Year",
        )
        s3 = Student(
            registration_number="24091A0501",
            name="Third Year Leader",
            date_of_birth=date(2005, 5, 10),
            password_hash=hash_secret("10/05/2005"),
            gender="Male",
            section="A1",
            year="III Year",
        )
        s4 = Student(
            registration_number="24091A0502",
            name="Third Year Member",
            date_of_birth=date(2005, 6, 10),
            password_hash=hash_secret("10/06/2005"),
            gender="Female",
            section="A1",
            year="III Year",
        )
        db.add_all([s1, s2, s3, s4])
        db.flush()

        t_second = Team(
            team_number="25CSE001",
            group_name="Group A",
            team_size=2,
            leader_student_id=s1.id,
            is_locked=True,
            approval_status="PENDING",
        )
        t_third = Team(
            team_number="24CSE001",
            group_name="Group A",
            team_size=2,
            leader_student_id=s3.id,
            is_locked=True,
            approval_status="PENDING",
        )
        db.add_all([t_second, t_third])
        db.flush()

        db.add_all(
            [
                TeamMember(
                    team_id=t_second.id,
                    student_id=s1.id,
                    is_leader=True,
                    member_order=1,
                    student_name=s1.name,
                    registration_number=s1.registration_number,
                    gender="Male",
                    mobile_number="9876543210",
                    email="s1@example.com",
                    section="A1",
                    group_name="Group A",
                    github_url="https://github.com/s1",
                    linkedin_url="https://linkedin.com/in/s1",
                ),
                TeamMember(
                    team_id=t_second.id,
                    student_id=s2.id,
                    is_leader=False,
                    member_order=2,
                    student_name=s2.name,
                    registration_number=s2.registration_number,
                    gender="Female",
                    mobile_number="9876543211",
                    email="s2@example.com",
                    section="A1",
                    group_name="Group A",
                    github_url="https://github.com/s2",
                    linkedin_url="https://linkedin.com/in/s2",
                ),
                TeamMember(
                    team_id=t_third.id,
                    student_id=s3.id,
                    is_leader=True,
                    member_order=1,
                    student_name=s3.name,
                    registration_number=s3.registration_number,
                    gender="Male",
                    mobile_number="9876543212",
                    email="s3@example.com",
                    section="A1",
                    group_name="Group A",
                    github_url="https://github.com/s3",
                    linkedin_url="https://linkedin.com/in/s3",
                ),
                TeamMember(
                    team_id=t_third.id,
                    student_id=s4.id,
                    is_leader=False,
                    member_order=2,
                    student_name=s4.name,
                    registration_number=s4.registration_number,
                    gender="Female",
                    mobile_number="9876543213",
                    email="s4@example.com",
                    section="A1",
                    group_name="Group A",
                    github_url="https://github.com/s4",
                    linkedin_url="https://linkedin.com/in/s4",
                ),
            ]
        )
        db.commit()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    settings = get_settings()
    with TestClient(app) as client:
        admin_token = client.post(
            "/api/auth/admin/login",
            json={
                "username": settings.DEFAULT_ADMIN_USERNAME,
                "password": settings.DEFAULT_ADMIN_PASSWORD,
            },
        ).json()["access_token"]
        admin_hdrs = {"Authorization": f"Bearer {admin_token}"}

        second_only = client.get(
            "/api/admin/teams?academic_year=Second%20Year", headers=admin_hdrs
        )
        assert second_only.status_code == 200
        assert [t["team_number"] for t in second_only.json()] == ["25CSE001"]
        assert second_only.json()[0]["academic_year"] == "Second Year"

        third_only = client.get(
            "/api/admin/teams?academic_year=Third%20Year", headers=admin_hdrs
        )
        assert third_only.status_code == 200
        assert [t["team_number"] for t in third_only.json()] == ["24CSE001"]
        assert third_only.json()[0]["academic_year"] == "Third Year"

        s_token = client.post(
            "/api/auth/student/login",
            json={"registration_number": "25091A0501", "password": "10/05/2006"},
        ).json()["access_token"]
        my_team = client.get(
            "/api/student/my-team", headers={"Authorization": f"Bearer {s_token}"}
        )
        assert my_team.status_code == 200
        assert my_team.json()["team"]["academic_year"] == "Second Year"
    app.dependency_overrides.clear()
    engine.dispose()
