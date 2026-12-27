from datetime import date, timedelta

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
    WeeklyProgress,
)
from app.rate_limit import _memory_buckets
from app.seed import ensure_seed_data
from app.security import hash_secret


def test_weekly_activities_faculty_and_student_progress_history():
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
        _memory_buckets.clear()
        s1 = Student(
            registration_number="25091A0501",
            name="Leader II",
            date_of_birth=date(2006, 5, 10),
            password_hash=hash_secret("10/05/2006"),
            gender="Male",
            section="A1",
            year="II Year",
        )
        s2 = Student(
            registration_number="25091A0502",
            name="Member II",
            date_of_birth=date(2006, 6, 10),
            password_hash=hash_secret("10/06/2006"),
            gender="Female",
            section="A1",
            year="II Year",
        )
        s3 = Student(
            registration_number="24091A0501",
            name="Leader III",
            date_of_birth=date(2005, 5, 10),
            password_hash=hash_secret("10/05/2005"),
            gender="Male",
            section="A1",
            year="III Year",
        )
        s4 = Student(
            registration_number="24091A0502",
            name="Member III",
            date_of_birth=date(2005, 6, 10),
            password_hash=hash_secret("10/06/2005"),
            gender="Female",
            section="A1",
            year="III Year",
        )
        fac = Faculty(
            faculty_code="FAC401",
            original_serial_number=1,
            name="Dr. Weekly Guide",
            designation="Professor",
            department="CSE",
            status="Active",
            max_teams=5,
        )
        db.add_all([s1, s2, s3, s4, fac])
        db.flush()

        acc = FacultyAccount(
            faculty_id=fac.id,
            faculty_name=fac.name,
            username="weeklyguide@rgmcet.edu.in",
            password_hash=hash_secret("Pass@1234"),
            role="faculty",
            is_active=True,
            must_change_password=False,
        )
        t_ii = Team(
            team_number="25CSE001",
            group_name="Group A",
            team_size=2,
            leader_student_id=s1.id,
            is_locked=True,
            approval_status="APPROVED",
        )
        t_iii = Team(
            team_number="24CSE001",
            group_name="Group A",
            team_size=2,
            leader_student_id=s3.id,
            is_locked=True,
            approval_status="APPROVED",
        )
        db.add_all([acc, t_ii, t_iii])
        db.flush()

        db.add_all(
            [
                TeamMember(
                    team_id=t_ii.id,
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
                    team_id=t_ii.id,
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
                TeamMember(
                    team_id=t_iii.id,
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
                    linkedin_url="https://www.linkedin.com/in/s3",
                ),
                TeamMember(
                    team_id=t_iii.id,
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
                    linkedin_url="https://www.linkedin.com/in/s4",
                ),
                FacultyTeamAllocation(team_id=t_ii.id, faculty_id=fac.id, allocated_by="ADMIN"),
                FacultyTeamAllocation(team_id=t_iii.id, faculty_id=fac.id, allocated_by="ADMIN"),
            ]
        )
        db.commit()
        t_ii_id, t_iii_id = t_ii.id, t_iii.id

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    today = date.today()
    with TestClient(app) as client:
        f_hdrs = {
            "Authorization": f"Bearer {client.post('/api/auth/faculty/login', json={'username': 'weeklyguide@rgmcet.edu.in', 'password': 'Pass@1234'}).json()['access_token']}"
        }
        l_ii_hdrs = {
            "Authorization": f"Bearer {client.post('/api/auth/student/login', json={'registration_number': '25091A0501', 'password': '10/05/2006'}).json()['access_token']}"
        }
        m_ii_hdrs = {
            "Authorization": f"Bearer {client.post('/api/auth/student/login', json={'registration_number': '25091A0502', 'password': '10/06/2006'}).json()['access_token']}"
        }
        l_iii_hdrs = {
            "Authorization": f"Bearer {client.post('/api/auth/student/login', json={'registration_number': '24091A0501', 'password': '10/05/2005'}).json()['access_token']}"
        }

        # 1. Faculty creates Week 1 for Second Year (overdue) and Week 1 for Third Year
        a1 = client.post(
            "/api/faculty/weekly-activities",
            headers=f_hdrs,
            json={
                "team_id": t_ii_id,
                "week_number": 1,
                "title": "Literature Survey",
                "description": "Collect 10 IEEE papers.",
                "expected_work": "Summary PDF",
                "start_date": str(today - timedelta(days=10)),
                "due_date": str(today - timedelta(days=2)),
            },
        )
        assert a1.status_code == 201, a1.text
        a1_id = a1.json()["id"]
        assert a1.json()["academic_year"] == "Second Year"
        assert a1.json()["is_overdue"] is True

        a2 = client.post(
            "/api/faculty/weekly-activities",
            headers=f_hdrs,
            json={
                "team_id": t_iii_id,
                "week_number": 1,
                "title": "System Design",
                "description": "Prepare architecture diagram.",
                "expected_work": "UML & ER diagrams",
                "start_date": str(today),
                "due_date": str(today + timedelta(days=7)),
            },
        )
        assert a2.status_code == 201, a2.text
        assert a2.json()["academic_year"] == "Third Year"

        # 2. Non-leader cannot update progress -> 403
        assert (
            client.post(
                f"/api/student/my-team/weekly-activities/{a1_id}/progress",
                headers=m_ii_hdrs,
                json={"status": "IN_PROGRESS", "work_summary": "Trying to edit"},
            ).status_code
            == 403
        )

        # 3. Other team's leader cannot update Team II's activity -> 403
        assert (
            client.post(
                f"/api/student/my-team/weekly-activities/{a1_id}/progress",
                headers=l_iii_hdrs,
                json={"status": "COMPLETED", "work_summary": "Cross team"},
            ).status_code
            == 403
        )

        # 4. Team II leader updates IN_PROGRESS then COMPLETED (preserving history!)
        p1 = client.post(
            f"/api/student/my-team/weekly-activities/{a1_id}/progress",
            headers=l_ii_hdrs,
            json={"status": "IN_PROGRESS", "work_summary": "Reviewed 6 papers"},
        )
        assert p1.status_code == 200
        p2 = client.post(
            f"/api/student/my-team/weekly-activities/{a1_id}/progress",
            headers=l_ii_hdrs,
            json={"status": "COMPLETED", "work_summary": "All 10 papers summarized"},
        )
        assert p2.status_code == 200
        assert p2.json()["current_status"] == "COMPLETED"
        assert len(p2.json()["progress_history"]) == 2

        # 5. Member sees updated status and summary
        m_acts = client.get("/api/student/my-team/weekly-activities", headers=m_ii_hdrs)
        assert m_acts.status_code == 200
        assert m_acts.json()[0]["current_status"] == "COMPLETED"
        assert m_acts.json()[0]["work_summary"] == "All 10 papers summarized"

        # 6. Faculty summary & Second Year filter
        f_summary = client.get(
            "/api/faculty/weekly-activities?academic_year=Second%20Year",
            headers=f_hdrs,
        )
        assert f_summary.status_code == 200
        assert f_summary.json()["total_activities"] == 1
        assert f_summary.json()["completed_count"] == 1
        assert f_summary.json()["overdue_count"] == 0
    app.dependency_overrides.clear()
    engine.dispose()
