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
    Student,
    Team,
    TeamMember,
)
from app.rate_limit import _memory_buckets
from app.seed import ensure_seed_data
from app.security import hash_secret


def test_project_title_submission_rejection_revision_and_approval(monkeypatch):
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

    dispatched = []
    monkeypatch.setattr(
        "app.services.project_title_service.dispatch_project_title_review_emails_background",
        lambda *args, **kwargs: dispatched.append(args),
    )

    with TestingSessionLocal() as db:
        ensure_seed_data(db)
        _memory_buckets.clear()
        s1 = Student(
            registration_number="25091A0501",
            name="Leader One",
            date_of_birth=date(2006, 5, 10),
            password_hash=hash_secret("10/05/2006"),
            gender="Male",
            section="A1",
            year="II Year",
        )
        s2 = Student(
            registration_number="25091A0502",
            name="Member Two",
            date_of_birth=date(2006, 6, 10),
            password_hash=hash_secret("10/06/2006"),
            gender="Female",
            section="A1",
            year="II Year",
        )
        fac1 = Faculty(
            faculty_code="FAC201",
            original_serial_number=1,
            name="Dr. Mentor A",
            designation="Professor",
            department="CSE",
            status="Active",
            max_teams=5,
        )
        fac2 = Faculty(
            faculty_code="FAC202",
            original_serial_number=2,
            name="Dr. Mentor B",
            designation="Professor",
            department="CSE",
            status="Active",
            max_teams=5,
        )
        db.add_all([s1, s2, fac1, fac2])
        db.flush()

        acc1 = FacultyAccount(
            faculty_id=fac1.id,
            faculty_name=fac1.name,
            username="mentora@rgmcet.edu.in",
            password_hash=hash_secret("Pass@1234"),
            role="faculty",
            is_active=True,
            must_change_password=False,
        )
        acc2 = FacultyAccount(
            faculty_id=fac2.id,
            faculty_name=fac2.name,
            username="mentorb@rgmcet.edu.in",
            password_hash=hash_secret("Pass@1234"),
            role="faculty",
            is_active=True,
            must_change_password=False,
        )
        team = Team(
            team_number="25CSE001",
            group_name="Group A",
            team_size=2,
            leader_student_id=s1.id,
            is_locked=True,
            approval_status="APPROVED",
        )
        db.add_all([acc1, acc2, team])
        db.flush()

        db.add_all(
            [
                TeamMember(
                    team_id=team.id,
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
                    linkedin_url="https://www.linkedin.com/in/s1",
                ),
                TeamMember(
                    team_id=team.id,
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
                    linkedin_url="https://www.linkedin.com/in/s2",
                ),
                FacultyTeamAllocation(
                    team_id=team.id, faculty_id=fac1.id, allocated_by="ADMIN"
                ),
            ]
        )
        db.commit()
        team_id = team.id

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        l_hdrs = {
            "Authorization": f"Bearer {client.post('/api/auth/student/login', json={'registration_number': '25091A0501', 'password': '10/05/2006'}).json()['access_token']}"
        }
        m_hdrs = {
            "Authorization": f"Bearer {client.post('/api/auth/student/login', json={'registration_number': '25091A0502', 'password': '10/06/2006'}).json()['access_token']}"
        }
        fa_hdrs = {
            "Authorization": f"Bearer {client.post('/api/auth/faculty/login', json={'username': 'mentora@rgmcet.edu.in', 'password': 'Pass@1234'}).json()['access_token']}"
        }
        fb_hdrs = {
            "Authorization": f"Bearer {client.post('/api/auth/faculty/login', json={'username': 'mentorb@rgmcet.edu.in', 'password': 'Pass@1234'}).json()['access_token']}"
        }

        # 1. Initially NOT_SUBMITTED
        init_res = client.get("/api/student/my-team/project-title", headers=m_hdrs)
        assert init_res.status_code == 200
        assert init_res.json()["status"] == "NOT_SUBMITTED"

        # 2. Non-leader cannot submit -> 403
        assert (
            client.post(
                "/api/student/my-team/project-title",
                headers=m_hdrs,
                json={"title": "Unauthorized Member Title"},
            ).status_code
            == 403
        )

        # 3. Leader submits v1 -> PENDING_REVIEW
        sub1 = client.post(
            "/api/student/my-team/project-title",
            headers=l_hdrs,
            json={"title": "Initial Smart Portal Title", "description": "V1 abstract"},
        )
        assert sub1.status_code == 200, sub1.text
        assert sub1.json()["status"] == "PENDING_REVIEW"
        assert sub1.json()["version"] == 1

        # 4. Faculty B cannot review Faculty A's team -> 403
        assert (
            client.post(
                f"/api/faculty/my-teams/{team_id}/title/approve", headers=fb_hdrs
            ).status_code
            == 403
        )

        # 5. Reject without suggestions/reason -> 422
        assert (
            client.post(
                f"/api/faculty/my-teams/{team_id}/title/reject",
                headers=fa_hdrs,
                json={"rejection_reason": "no", "faculty_suggestions": "no"},
            ).status_code
            == 422
        )

        # 6. Faculty A rejects with reason and suggestions -> REJECTED
        rej = client.post(
            f"/api/faculty/my-teams/{team_id}/title/reject",
            headers=fa_hdrs,
            json={
                "rejection_reason": "Title is too generic for IEEE scope.",
                "faculty_suggestions": "Specify the ML algorithm and dataset domain.",
            },
        )
        assert rej.status_code == 200, rej.text
        assert rej.json()["status"] == "REJECTED"
        assert len(dispatched) == 1

        # 7. Member sees rejection reason and suggestions
        m_view = client.get("/api/student/my-team/project-title", headers=m_hdrs)
        assert m_view.json()["status"] == "REJECTED"
        assert "generic" in m_view.json()["rejection_reason"]
        assert "ML algorithm" in m_view.json()["faculty_suggestions"]

        # 8. Leader resubmits v2 -> RESUBMITTED (history retained)
        sub2 = client.post(
            "/api/student/my-team/project-title",
            headers=l_hdrs,
            json={"title": "CNN-Based Smart Campus Attendance System"},
        )
        assert sub2.status_code == 200, sub2.text
        assert sub2.json()["status"] == "RESUBMITTED"
        assert sub2.json()["version"] == 2
        assert len(sub2.json()["history"]) == 2

        # 9. Faculty A approves v2 -> APPROVED
        app_res = client.post(
            f"/api/faculty/my-teams/{team_id}/title/approve", headers=fa_hdrs
        )
        assert app_res.status_code == 200, app_res.text
        assert app_res.json()["status"] == "APPROVED"
        assert app_res.json()["reviewed_by_faculty_name"] == "Dr. Mentor A"
        assert len(dispatched) == 2

        # 10. Duplicate approve or resubmit after APPROVED -> 409
        assert (
            client.post(
                f"/api/faculty/my-teams/{team_id}/title/approve", headers=fa_hdrs
            ).status_code
            == 409
        )
        assert (
            client.post(
                "/api/student/my-team/project-title",
                headers=l_hdrs,
                json={"title": "Another Title After Approval"},
            ).status_code
            == 409
        )
    app.dependency_overrides.clear()
    engine.dispose()
