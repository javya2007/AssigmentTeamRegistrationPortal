from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import (
    Faculty,
    FacultyAccount,
    FacultyTeamAllocation,
    ProjectTitleSubmission,
    Student,
    Team,
    TeamMember,
)
from app.rate_limit import _memory_buckets
from app.seed import ensure_seed_data
from app.security import hash_secret


def test_project_review_history_and_rbac():
    _memory_buckets.clear()
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    TestingSessionLocal = sessionmaker(
        bind=engine, autocommit=False, autoflush=False, expire_on_commit=False
    )
    Base.metadata.create_all(bind=engine)

    with TestingSessionLocal() as db:
        ensure_seed_data(db)
        s1 = Student(
            registration_number="24091A0501",
            name="Review Lead",
            date_of_birth=date(2006, 1, 1),
            password_hash=hash_secret("01/01/2006"),
            gender="Male",
            section="A1",
            year="III Year",
        )
        fac1 = Faculty(
            faculty_code="FAC951",
            original_serial_number=1,
            name="Dr. Review Guide",
            designation="Professor",
            department="CSE",
            status="Active",
            max_teams=5,
        )
        fac2 = Faculty(
            faculty_code="FAC952",
            original_serial_number=2,
            name="Dr. Other Review Guide",
            designation="Professor",
            department="CSE",
            status="Active",
            max_teams=5,
        )
        db.add_all([s1, fac1, fac2])
        db.flush()

        acc1 = FacultyAccount(
            faculty_id=fac1.id,
            faculty_name=fac1.name,
            username="rev1@rgmcet.edu.in",
            password_hash=hash_secret("Pass@1234"),
            role="faculty",
            is_active=True,
            must_change_password=False,
        )
        acc2 = FacultyAccount(
            faculty_id=fac2.id,
            faculty_name=fac2.name,
            username="rev2@rgmcet.edu.in",
            password_hash=hash_secret("Pass@1234"),
            role="faculty",
            is_active=True,
            must_change_password=False,
        )
        t = Team(
            team_number="24CSE010",
            group_name="Group A",
            team_size=2,
            leader_student_id=s1.id,
            approval_status="APPROVED",
            is_locked=True,
        )
        db.add_all([acc1, acc2, t])
        db.flush()

        db.add_all(
            [
                TeamMember(
                    team_id=t.id,
                    student_id=s1.id,
                    is_leader=True,
                    member_order=1,
                    student_name=s1.name,
                    registration_number=s1.registration_number,
                    gender=s1.gender,
                    section=s1.section,
                    mobile_number="9876543210",
                    email="r1@rgmcet.edu.in",
                    group_name="Group A",
                    github_url="https://github.com/r1",
                    linkedin_url="https://linkedin.com/in/r1",
                ),
                FacultyTeamAllocation(faculty_id=fac1.id, team_id=t.id, allocated_by="admin"),
                ProjectTitleSubmission(
                    team_id=t.id,
                    version=1,
                    title="AI Campus Assistant",
                    status="APPROVED",
                    submitted_by=s1.registration_number,
                ),
            ]
        )
        db.commit()
        team_id = t.id

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            f1_hdrs = {
                "Authorization": f"Bearer {client.post('/api/faculty/login', json={'username': 'rev1@rgmcet.edu.in', 'password': 'Pass@1234'}).json()['access_token']}"
            }
            f2_hdrs = {
                "Authorization": f"Bearer {client.post('/api/faculty/login', json={'username': 'rev2@rgmcet.edu.in', 'password': 'Pass@1234'}).json()['access_token']}"
            }
            st_hdrs = {
                "Authorization": f"Bearer {client.post('/api/auth/student/login', json={'registration_number': '24091A0501', 'password': '01/01/2006'}).json()['access_token']}"
            }

            # Cross-faculty RBAC -> 403
            forb = client.post(
                f"/api/faculty/my-teams/{team_id}/reviews",
                headers=f2_hdrs,
                json={
                    "review_stage": "Review 1",
                    "review_date": "2026-12-28",
                    "review_status": "COMPLETED",
                    "progress_percentage": 30,
                    "faculty_remarks": "Unauthorized review",
                },
            )
            assert forb.status_code == 403

            # Review 1 -> 35%
            r1 = client.post(
                f"/api/faculty/my-teams/{team_id}/reviews",
                headers=f1_hdrs,
                json={
                    "review_stage": "Review 1",
                    "review_date": "2026-12-28",
                    "review_status": "COMPLETED",
                    "progress_percentage": 35,
                    "next_review_date": "2027-01-10",
                    "faculty_remarks": "Literature survey complete",
                },
            )
            assert r1.status_code == 201
            assert r1.json()["review_number"] == 1

            # Review 2 -> 75% (preserves Review 1)
            r2 = client.post(
                f"/api/faculty/my-teams/{team_id}/reviews",
                headers=f1_hdrs,
                json={
                    "review_stage": "Review 2",
                    "review_date": "2027-01-10",
                    "review_status": "APPROVED",
                    "progress_percentage": 75,
                    "faculty_remarks": "Core backend working",
                },
            )
            assert r2.status_code == 201
            assert r2.json()["review_number"] == 2

            # Student sees full review history and 75% progress
            st_rev = client.get("/api/student/my-team/reviews", headers=st_hdrs)
            assert st_rev.status_code == 200
            assert st_rev.json()["latest_progress_percentage"] == 75
            assert st_rev.json()["total_reviews"] == 2
            assert [r["review_stage"] for r in st_rev.json()["reviews"]] == ["Review 1", "Review 2"]
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
