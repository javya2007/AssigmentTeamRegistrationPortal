from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import Faculty, FacultyAccount, Student, Team, TeamMember
from app.rate_limit import _memory_buckets
from app.seed import ensure_seed_data
from app.security import hash_secret


def test_student_faculty_confirmation_rejection_and_reselection():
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
            name="Lead Student",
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
            faculty_code="FAC901",
            original_serial_number=1,
            name="Dr. Alpha Guide",
            designation="Professor",
            department="CSE",
            status="Active",
            is_eligible_for_selection=True,
            iii_year_capacity=10,
            max_teams=5,
        )
        fac2 = Faculty(
            faculty_code="FAC902",
            original_serial_number=2,
            name="Dr. Beta Guide",
            designation="Associate Professor",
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
            username="alpha@rgmcet.edu.in",
            password_hash=hash_secret("Pass@1234"),
            role="faculty",
            is_active=True,
            must_change_password=False,
        )
        t = Team(
            team_number="24CSE001",
            group_name="Group A",
            team_size=2,
            leader_student_id=s1.id,
            is_locked=True,
        )
        db.add_all([acc1, t])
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
                    email="s1@rgmcet.edu.in",
                    group_name="Group A",
                    github_url="https://github.com/s1",
                    linkedin_url="https://linkedin.com/in/s1",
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
                    email="s2@rgmcet.edu.in",
                    group_name="Group A",
                    github_url="https://github.com/s2",
                    linkedin_url="https://linkedin.com/in/s2",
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
            st_login = client.post(
                "/api/auth/student/login",
                json={"registration_number": "24091A0501", "password": "10/05/2006"},
            )
            assert st_login.status_code == 200
            st_hdrs = {"Authorization": f"Bearer {st_login.json()['access_token']}"}

            # 1. Submitting without meeting_confirmed=True must fail with 422
            bad_sel = client.post(
                "/api/teams/faculty-guide",
                headers=st_hdrs,
                json={"faculty_id": fac1_id, "meeting_confirmed": False},
            )
            assert bad_sel.status_code == 422

            # 2. Submitting with meeting_confirmed=True succeeds with PENDING status
            ok_sel = client.post(
                "/api/teams/faculty-guide",
                headers=st_hdrs,
                json={"faculty_id": fac1_id, "meeting_confirmed": True},
            )
            assert ok_sel.status_code == 201
            assert ok_sel.json()["selection"]["approval_status"] == "PENDING"
            assert ok_sel.json()["selection"]["meeting_confirmed"] is True

            status_pending = client.get("/api/teams/faculty-guide", headers=st_hdrs)
            assert status_pending.status_code == 200
            assert status_pending.json()["message"] == "Waiting for Faculty Approval"
            assert status_pending.json()["can_choose_another_faculty"] is False

            # 3. Faculty rejects with reason
            fac_login = client.post(
                "/api/faculty/login",
                json={"username": "alpha@rgmcet.edu.in", "password": "Pass@1234"},
            )
            assert fac_login.status_code == 200
            fac_hdrs = {"Authorization": f"Bearer {fac_login.json()['access_token']}"}

            rej = client.post(
                f"/api/faculty/my-teams/{team_id}/reject",
                headers=fac_hdrs,
                json={"rejection_reason": "Slots full for this topic"},
            )
            assert rej.status_code == 200

            # 4. Student sees rejection + can_choose_another_faculty=True + history
            status_rej = client.get("/api/teams/faculty-guide", headers=st_hdrs)
            assert status_rej.status_code == 200
            rj = status_rej.json()
            assert rj["message"] == "Your Faculty Has Rejected Your Team"
            assert rj["can_choose_another_faculty"] is True
            assert rj["selection"]["rejection_reason"] == "Slots full for this topic"
            assert len(rj["selection_history"]) == 1
            assert rj["selection_history"][0]["approval_status"] == "REJECTED"

            # 5. Student chooses another faculty (fac2)
            resel = client.post(
                "/api/teams/faculty-guide",
                headers=st_hdrs,
                json={"faculty_id": fac2_id, "meeting_confirmed": True},
            )
            assert resel.status_code == 201
            assert resel.json()["selection"]["faculty_id"] == fac2_id
            assert resel.json()["selection"]["approval_status"] == "PENDING"

            status_after = client.get("/api/teams/faculty-guide", headers=st_hdrs)
            assert status_after.status_code == 200
            assert len(status_after.json()["selection_history"]) == 2

            # 6. Faculty meeting tracking: alpha (no longer assigned) gets 403
            forbidden_meeting = client.post(
                f"/api/faculty/my-teams/{team_id}/meeting",
                headers=fac_hdrs,
                json={"status": "COMPLETED", "remarks": "Should fail"},
            )
            assert forbidden_meeting.status_code == 403

            # Verify fac1 CAN verify meeting for a team still assigned to fac1:
            # Test with a second team or verify fac_hdrs on an assigned team:
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_faculty_meeting_tracking_verification():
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
            registration_number="25091A0501",
            name="Meeting Student",
            date_of_birth=date(2007, 1, 1),
            password_hash=hash_secret("01/01/2007"),
            gender="Male",
            section="A1",
            year="II Year",
        )
        fac = Faculty(
            faculty_code="FAC903",
            original_serial_number=3,
            name="Dr. Meeting Guide",
            designation="Professor",
            department="CSE",
            status="Active",
            is_eligible_for_selection=True,
            ii_year_capacity=10,
            max_teams=5,
        )
        db.add_all([s1, fac])
        db.flush()
        acc = FacultyAccount(
            faculty_id=fac.id,
            faculty_name=fac.name,
            username="meeting@rgmcet.edu.in",
            password_hash=hash_secret("Pass@1234"),
            role="faculty",
            is_active=True,
            must_change_password=False,
        )
        t = Team(
            team_number="25CSE001",
            group_name="Group A",
            team_size=2,
            leader_student_id=s1.id,
            is_locked=True,
        )
        db.add_all([acc, t])
        db.flush()
        db.add(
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
                email="m1@rgmcet.edu.in",
                group_name="Group A",
                github_url="https://github.com/m1",
                linkedin_url="https://linkedin.com/in/m1",
            )
        )
        db.commit()
        fac_id, team_id = fac.id, t.id

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            st_login = client.post(
                "/api/auth/student/login",
                json={"registration_number": "25091A0501", "password": "01/01/2007"},
            )
            st_hdrs = {"Authorization": f"Bearer {st_login.json()['access_token']}"}
            sel = client.post(
                "/api/teams/faculty-guide",
                headers=st_hdrs,
                json={"faculty_id": fac_id, "meeting_confirmed": True},
            )
            assert sel.status_code == 201

            fac_login = client.post(
                "/api/faculty/login",
                json={"username": "meeting@rgmcet.edu.in", "password": "Pass@1234"},
            )
            fac_hdrs = {"Authorization": f"Bearer {fac_login.json()['access_token']}"}

            res = client.post(
                f"/api/faculty/my-teams/{team_id}/meeting",
                headers=fac_hdrs,
                json={
                    "status": "COMPLETED",
                    "meeting_date": "2026-12-28",
                    "next_meeting_date": "2027-01-04",
                    "remarks": "Discussed architecture and scope",
                },
            )
            assert res.status_code == 200
            assert res.json()["faculty_meeting_status"] == "COMPLETED"

            teams_res = client.get("/api/faculty/my-teams", headers=fac_hdrs)
            assert teams_res.status_code == 200
            assert teams_res.json()[0]["meeting_confirmed_by_student"] is True
            assert teams_res.json()[0]["faculty_meeting_status"] == "COMPLETED"
            assert teams_res.json()[0]["faculty_meeting_remarks"] == "Discussed architecture and scope"
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
