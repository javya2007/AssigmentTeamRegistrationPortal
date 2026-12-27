from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import (
    AllocationHistory,
    Faculty,
    FacultyAccount,
    FacultyAuditLog,
    FacultyTeamAllocation,
    ProjectTitleSubmission,
    Student,
    Team,
    TeamMember,
)
from app.rate_limit import _memory_buckets
from app.seed import ensure_seed_data
from app.security import hash_secret


def test_faculty_clear_all_teams_scope_a_preserves_data_and_other_faculty():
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
            name="Leader A",
            date_of_birth=date(2006, 5, 10),
            password_hash=hash_secret("10/05/2006"),
            gender="Male",
            section="A1",
            year="II Year",
        )
        s2 = Student(
            registration_number="25091A0502",
            name="Member A",
            date_of_birth=date(2006, 6, 10),
            password_hash=hash_secret("10/06/2006"),
            gender="Female",
            section="A1",
            year="II Year",
        )
        s3 = Student(
            registration_number="25091A0503",
            name="Leader B",
            date_of_birth=date(2006, 7, 10),
            password_hash=hash_secret("10/07/2006"),
            gender="Male",
            section="A2",
            year="II Year",
        )
        s4 = Student(
            registration_number="25091A0504",
            name="Member B",
            date_of_birth=date(2006, 8, 10),
            password_hash=hash_secret("10/08/2006"),
            gender="Female",
            section="A2",
            year="II Year",
        )
        fac1 = Faculty(
            faculty_code="FAC301",
            original_serial_number=1,
            name="Dr. Faculty A",
            designation="Professor",
            department="CSE",
            status="Active",
            max_teams=5,
        )
        fac2 = Faculty(
            faculty_code="FAC302",
            original_serial_number=2,
            name="Dr. Faculty B",
            designation="Professor",
            department="CSE",
            status="Active",
            max_teams=5,
        )
        db.add_all([s1, s2, s3, s4, fac1, fac2])
        db.flush()

        acc1 = FacultyAccount(
            faculty_id=fac1.id,
            faculty_name=fac1.name,
            username="facultya@rgmcet.edu.in",
            password_hash=hash_secret("Pass@1234"),
            role="faculty",
            is_active=True,
            must_change_password=False,
        )
        acc2 = FacultyAccount(
            faculty_id=fac2.id,
            faculty_name=fac2.name,
            username="facultyb@rgmcet.edu.in",
            password_hash=hash_secret("Pass@1234"),
            role="faculty",
            is_active=True,
            must_change_password=False,
        )
        t1 = Team(
            team_number="25CSE001",
            group_name="Group A",
            team_size=2,
            leader_student_id=s1.id,
            is_locked=True,
            approval_status="APPROVED",
        )
        t2 = Team(
            team_number="25CSE002",
            group_name="Group A",
            team_size=2,
            leader_student_id=s3.id,
            is_locked=True,
            approval_status="PENDING",
        )
        db.add_all([acc1, acc2, t1, t2])
        db.flush()

        db.add_all(
            [
                TeamMember(
                    team_id=t1.id,
                    student_id=s1.id,
                    is_leader=True,
                    member_order=1,
                    student_name=s1.name,
                    registration_number=s1.registration_number,
                    gender="Male",
                    mobile_number="9876543210",
                    email="a1@example.com",
                    section="A1",
                    group_name="Group A",
                    github_url="https://github.com/a1",
                    linkedin_url="https://www.linkedin.com/in/a1",
                ),
                TeamMember(
                    team_id=t1.id,
                    student_id=s2.id,
                    is_leader=False,
                    member_order=2,
                    student_name=s2.name,
                    registration_number=s2.registration_number,
                    gender="Female",
                    mobile_number="9876543211",
                    email="a2@example.com",
                    section="A1",
                    group_name="Group A",
                    github_url="https://github.com/a2",
                    linkedin_url="https://www.linkedin.com/in/a2",
                ),
                TeamMember(
                    team_id=t2.id,
                    student_id=s3.id,
                    is_leader=True,
                    member_order=1,
                    student_name=s3.name,
                    registration_number=s3.registration_number,
                    gender="Male",
                    mobile_number="9876543212",
                    email="b1@example.com",
                    section="A2",
                    group_name="Group A",
                    github_url="https://github.com/b1",
                    linkedin_url="https://www.linkedin.com/in/b1",
                ),
                TeamMember(
                    team_id=t2.id,
                    student_id=s4.id,
                    is_leader=False,
                    member_order=2,
                    student_name=s4.name,
                    registration_number=s4.registration_number,
                    gender="Female",
                    mobile_number="9876543213",
                    email="b2@example.com",
                    section="A2",
                    group_name="Group A",
                    github_url="https://github.com/b2",
                    linkedin_url="https://www.linkedin.com/in/b2",
                ),
                FacultyTeamAllocation(team_id=t1.id, faculty_id=fac1.id, allocated_by="ADMIN"),
                FacultyTeamAllocation(team_id=t2.id, faculty_id=fac2.id, allocated_by="ADMIN"),
                ProjectTitleSubmission(
                    team_id=t1.id,
                    version=1,
                    title="Preserved Approved Title",
                    status="APPROVED",
                    submitted_by=s1.registration_number,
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
    with TestClient(app) as client:
        fa_hdrs = {
            "Authorization": f"Bearer {client.post('/api/auth/faculty/login', json={'username': 'facultya@rgmcet.edu.in', 'password': 'Pass@1234'}).json()['access_token']}"
        }
        fb_hdrs = {
            "Authorization": f"Bearer {client.post('/api/auth/faculty/login', json={'username': 'facultyb@rgmcet.edu.in', 'password': 'Pass@1234'}).json()['access_token']}"
        }
        s1_hdrs = {
            "Authorization": f"Bearer {client.post('/api/auth/student/login', json={'registration_number': '25091A0501', 'password': '10/05/2006'}).json()['access_token']}"
        }

        # 1. Unauthenticated -> 401; Student -> 403
        client.cookies.clear()
        assert (
            client.post(
                "/api/faculty/my-teams/clear-all",
                json={"confirm_text": "CLEAR MY TEAMS"},
            ).status_code
            == 401
        )
        assert (
            client.post(
                "/api/faculty/my-teams/clear-all",
                headers=s1_hdrs,
                json={"confirm_text": "CLEAR MY TEAMS"},
            ).status_code
            == 403
        )

        # 2. Wrong confirmation text -> 400
        assert (
            client.post(
                "/api/faculty/my-teams/clear-all",
                headers=fa_hdrs,
                json={"confirm_text": "WRONG"},
            ).status_code
            == 400
        )

        # 3. Faculty A clears only their assigned teams
        res = client.post(
            "/api/faculty/my-teams/clear-all",
            headers=fa_hdrs,
            json={"confirm_text": "CLEAR MY TEAMS", "reason": "End of semester cleanup"},
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["cleared_count"] == 1
        assert body["affected_team_numbers"] == ["25CSE001"]

        # 4. Faculty A now sees 0 assigned teams; Faculty B still sees 25CSE002
        assert client.get("/api/faculty/my-teams", headers=fa_hdrs).json() == []
        fb_teams = client.get("/api/faculty/my-teams", headers=fb_hdrs).json()
        assert [t["team_number"] for t in fb_teams] == ["25CSE002"]

    with TestingSessionLocal() as db:
        # 5. Students, teams, title history, and audit logs are preserved
        assert db.query(Student).count() == 4
        assert db.query(Team).count() == 2
        assert db.query(TeamMember).count() == 4
        assert db.query(ProjectTitleSubmission).count() == 1
        assert (
            db.query(AllocationHistory)
            .filter(AllocationHistory.action == "UNALLOCATE")
            .count()
            == 1
        )
        assert (
            db.query(FacultyAuditLog)
            .filter(FacultyAuditLog.action == "UNALLOCATE")
            .count()
            == 1
        )
    app.dependency_overrides.clear()
    engine.dispose()
