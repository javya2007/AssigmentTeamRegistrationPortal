from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import (
    Admin,
    Faculty,
    FacultyAccount,
    FacultySelectionHistory,
    Student,
    Team,
    TeamMember,
)
from app.rate_limit import _memory_buckets
from app.seed import ensure_seed_data
from app.security import hash_secret


def test_faculty_approval_lock_and_clear_reset_all_12_scenarios():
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
        admin = db.query(Admin).first()
        if admin is None:
            admin = Admin(username="admin_lock", password_hash=hash_secret("Admin@123"))
            db.add(admin)
        else:
            admin.username = "admin_lock"
            admin.password_hash = hash_secret("Admin@123")

        s1 = Student(
            registration_number="24091A0501",
            name="Lead One",
            date_of_birth=date(2006, 5, 10),
            password_hash=hash_secret("10/05/2006"),
            gender="Male",
            section="A1",
            year="III Year",
        )
        s2 = Student(
            registration_number="24091A0502",
            name="Member Two",
            date_of_birth=date(2006, 6, 10),
            password_hash=hash_secret("10/06/2006"),
            gender="Female",
            section="A1",
            year="III Year",
        )
        fac1 = Faculty(
            faculty_code="FAC961",
            original_serial_number=1,
            name="Dr. First Guide",
            designation="Professor",
            department="CSE",
            status="Active",
            is_eligible_for_selection=True,
            iii_year_capacity=10,
            max_teams=5,
        )
        fac2 = Faculty(
            faculty_code="FAC962",
            original_serial_number=2,
            name="Dr. Second Guide",
            designation="Professor",
            department="CSE",
            status="Active",
            is_eligible_for_selection=True,
            iii_year_capacity=10,
            max_teams=5,
        )
        db.add_all([s1, s2, fac1, fac2])
        db.flush()

        acc1 = FacultyAccount(
            faculty_id=fac1.id,
            faculty_name=fac1.name,
            username="first@rgmcet.edu.in",
            password_hash=hash_secret("Pass@1234"),
            role="faculty",
            is_active=True,
            must_change_password=False,
        )
        acc2 = FacultyAccount(
            faculty_id=fac2.id,
            faculty_name=fac2.name,
            username="second@rgmcet.edu.in",
            password_hash=hash_secret("Pass@1234"),
            role="faculty",
            is_active=True,
            must_change_password=False,
        )
        t = Team(
            team_number="24CSE050",
            group_name="Group A",
            team_size=2,
            leader_student_id=s1.id,
            approval_status="NOT_SELECTED",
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
                    email="l1@rgmcet.edu.in",
                    group_name="Group A",
                    github_url="https://github.com/l1",
                    linkedin_url="https://linkedin.com/in/l1",
                ),
                TeamMember(
                    team_id=t.id,
                    student_id=s2.id,
                    is_leader=False,
                    member_order=2,
                    student_name=s2.name,
                    registration_number=s2.registration_number,
                    gender=s2.gender,
                    section=s2.section,
                    mobile_number="9876543211",
                    email="m2@rgmcet.edu.in",
                    group_name="Group A",
                    github_url="https://github.com/m2",
                    linkedin_url="https://linkedin.com/in/m2",
                ),
            ]
        )
        db.commit()
        fac1_id, fac2_id, team_id = fac1.id, fac2.id, t.id

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            st_hdrs = {
                "Authorization": f"Bearer {client.post('/api/auth/student/login', json={'registration_number': '24091A0501', 'password': '10/05/2006'}).json()['access_token']}"
            }
            f1_hdrs = {
                "Authorization": f"Bearer {client.post('/api/faculty/login', json={'username': 'first@rgmcet.edu.in', 'password': 'Pass@1234'}).json()['access_token']}"
            }
            f2_hdrs = {
                "Authorization": f"Bearer {client.post('/api/faculty/login', json={'username': 'second@rgmcet.edu.in', 'password': 'Pass@1234'}).json()['access_token']}"
            }
            adm_hdrs = {
                "Authorization": f"Bearer {client.post('/api/auth/admin/login', json={'username': 'admin_lock', 'password': 'Admin@123'}).json()['access_token']}"
            }

            # 1. Student selects fac1 (PENDING) -> Cannot submit project title (403)
            sel1 = client.post(
                "/api/teams/faculty-guide",
                headers=st_hdrs,
                json={"faculty_id": fac1_id, "meeting_confirmed": True},
            )
            assert sel1.status_code == 201
            t_locked = client.post(
                "/api/student/my-team/project-title",
                headers=st_hdrs,
                json={"title": "Attempt Before Approval"},
            )
            assert t_locked.status_code == 403

            # 3. Faculty rejects team -> Cannot submit project title (403)
            rej = client.post(
                f"/api/faculty/my-teams/{team_id}/reject",
                headers=f1_hdrs,
                json={"rejection_reason": "Topic mismatch"},
            )
            assert rej.status_code == 200
            t_rej = client.post(
                "/api/student/my-team/project-title",
                headers=st_hdrs,
                json={"title": "Attempt After Reject"},
            )
            assert t_rej.status_code == 403

            # 4. Student selects another faculty (fac2) -> Title remains locked (403)
            sel2 = client.post(
                "/api/teams/faculty-guide",
                headers=st_hdrs,
                json={"faculty_id": fac2_id, "meeting_confirmed": True},
            )
            assert sel2.status_code == 201
            t_pend2 = client.post(
                "/api/student/my-team/project-title",
                headers=st_hdrs,
                json={"title": "Attempt While Pending Fac2"},
            )
            assert t_pend2.status_code == 403

            # 5 & 2. New faculty (fac2) approves -> Title unlocked and approved
            app2 = client.post(f"/api/faculty/my-teams/{team_id}/approve", headers=f2_hdrs)
            assert app2.status_code == 200
            t_ok = client.post(
                "/api/student/my-team/project-title",
                headers=st_hdrs,
                json={"title": "Approved Team Title V1"},
            )
            assert t_ok.status_code == 200
            t_app = client.post(
                f"/api/faculty/my-teams/{team_id}/title/approve",
                headers=f2_hdrs,
            )
            assert t_app.status_code == 200

            # 7. Faculty clears allocated teams -> Team becomes NOT_SELECTED
            f_clr = client.post(
                "/api/faculty/my-teams/clear-all",
                headers=f2_hdrs,
                json={"confirm_text": "CLEAR MY TEAMS", "reason": "Rebalancing"},
            )
            assert f_clr.status_code == 200
            assert f_clr.json()["cleared_count"] == 1

            # 9. Previous faculty (fac2) cannot approve or review cleared team -> 403
            f2_forb = client.post(f"/api/faculty/my-teams/{team_id}/approve", headers=f2_hdrs)
            assert f2_forb.status_code == 403

            # 8 & 11. Cleared team can select faculty again, old title approval cannot bypass new approval
            st_team = client.get("/api/student/my-team", headers=st_hdrs)
            assert st_team.status_code == 200
            assert st_team.json()["team"]["approval_status"] == "NOT_SELECTED"
            assert st_team.json()["team"]["project_title"]["status"] == "NOT_SUBMITTED"
            assert len(st_team.json()["team"]["project_title"]["history"]) == 1

            # Direct API call while NOT_SELECTED -> 403
            assert (
                client.post(
                    "/api/student/my-team/project-title",
                    headers=st_hdrs,
                    json={"title": "Bypass After Clear"},
                ).status_code
                == 403
            )

            # Re-select fac1 -> Admin clears all -> Team becomes NOT_SELECTED again
            sel3 = client.post(
                "/api/teams/faculty-guide",
                headers=st_hdrs,
                json={"faculty_id": fac1_id, "meeting_confirmed": True},
            )
            assert sel3.status_code == 201

            # 6. Admin clears all faculty allocations -> Team becomes NOT_SELECTED
            adm_clr = client.post(
                "/api/admin/faculty/allocations/clear-all",
                headers=adm_hdrs,
            )
            assert adm_clr.status_code == 200
            assert adm_clr.json()["cleared_count"] == 1

            st_after_adm = client.get("/api/student/my-team", headers=st_hdrs)
            assert st_after_adm.json()["team"]["approval_status"] == "NOT_SELECTED"

            # 10. Historical allocation records remain in FacultySelectionHistory
            with TestingSessionLocal() as db:
                hist = db.query(FacultySelectionHistory).filter(
                    FacultySelectionHistory.team_id == team_id
                ).all()
                assert len(hist) == 3
                assert all(not h.is_active for h in hist)
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
