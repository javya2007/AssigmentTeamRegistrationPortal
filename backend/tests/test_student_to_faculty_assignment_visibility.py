from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import get_settings
from app.database import Base, get_db
from app.main import app
from app.models import (
    Faculty,
    FacultyAccount,
    FacultyTeamAllocation,
    PortalServerConfig,
    Student,
    Team,
    TeamMember,
)
from app.rate_limit import _memory_buckets
from app.seed import ensure_seed_data
from app.security import hash_secret


def _build_sqlite_client():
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
    return engine, TestingSessionLocal


def test_student_select_faculty_visibility_clear_and_reselect():
    engine, TestingSessionLocal = _build_sqlite_client()
    try:
        with TestingSessionLocal() as db:
            ensure_seed_data(db)
            cfg = db.query(PortalServerConfig).filter(PortalServerConfig.id == 1).first()
            cfg.faculty_selection_status = "RUNNING"

            fac_a = Faculty(
                faculty_code="FAC801",
                original_serial_number=1,
                name="Dr. M. Sravan Kumar Reddy",
                designation="Assoc. Professor",
                department="CSE",
                ii_year_capacity=10,
                iii_year_capacity=10,
                max_teams=10,
                is_eligible_for_selection=True,
                status="Active",
            )
            fac_b = Faculty(
                faculty_code="FAC802",
                original_serial_number=2,
                name="Dr. Faculty Beta",
                designation="Professor",
                department="CSE",
                ii_year_capacity=10,
                iii_year_capacity=10,
                max_teams=10,
                is_eligible_for_selection=True,
                status="Active",
            )
            db.add_all([fac_a, fac_b])
            db.flush()

            # Account A starts unlinked (faculty_id=None) like seeded test accounts,
            # verifying auto-link by normalized name works on dashboard load.
            acc_a = FacultyAccount(
                faculty_id=None,
                faculty_name="M. Sravan Kumar Reddy",
                username="fac_a@rgmcet.edu.in",
                password_hash=hash_secret("rgm@123"),
                role="faculty",
                is_active=True,
                must_change_password=False,
            )
            acc_b = FacultyAccount(
                faculty_id=fac_b.id,
                faculty_name=fac_b.name,
                username="fac_b@rgmcet.edu.in",
                password_hash=hash_secret("rgm@123"),
                role="faculty",
                is_active=True,
                must_change_password=False,
            )
            db.add_all([acc_a, acc_b])

            s_third = Student(
                registration_number="24091A0501",
                name="Third Year Leader",
                gender="Male",
                date_of_birth=date(2005, 5, 10),
                password_hash=hash_secret("10/05/2005"),
                section="A1",
                cgpa=8.5,
            )
            s_third_m2 = Student(
                registration_number="24091A0502",
                name="Third Year Member",
                gender="Female",
                date_of_birth=date(2005, 6, 11),
                password_hash=hash_secret("11/06/2005"),
                section="A1",
                cgpa=8.7,
            )
            s_second = Student(
                registration_number="25091A0501",
                name="Second Year Leader",
                gender="Male",
                date_of_birth=date(2006, 4, 15),
                password_hash=hash_secret("15/04/2006"),
                section="A2",
                cgpa=8.2,
            )
            s_second_m2 = Student(
                registration_number="25091A0502",
                name="Second Year Member",
                gender="Female",
                date_of_birth=date(2006, 7, 20),
                password_hash=hash_secret("20/07/2006"),
                section="A2",
                cgpa=8.4,
            )
            db.add_all([s_third, s_third_m2, s_second, s_second_m2])
            db.flush()

            team_3 = Team(
                team_number="24CSE091",
                group_name="Group A",
                team_size=2,
                leader_student_id=s_third.id,
                is_locked=True,
            )
            team_2 = Team(
                team_number="25CSE091",
                group_name="Group A",
                team_size=2,
                leader_student_id=s_second.id,
                is_locked=True,
            )
            db.add_all([team_3, team_2])
            db.flush()

            db.add_all(
                [
                    TeamMember(
                        team_id=team_3.id,
                        student_id=s_third.id,
                        member_order=1,
                        is_leader=True,
                        student_name=s_third.name,
                        registration_number=s_third.registration_number,
                        gender="Male",
                        mobile_number="9876543210",
                        email="t3l@rgmcet.edu.in",
                        cgpa=8.5,
                        section="A1",
                        group_name="Group A",
                        github_url="https://github.com/test3l",
                        linkedin_url="https://linkedin.com/in/test3l",
                    ),
                    TeamMember(
                        team_id=team_3.id,
                        student_id=s_third_m2.id,
                        member_order=2,
                        is_leader=False,
                        student_name=s_third_m2.name,
                        registration_number=s_third_m2.registration_number,
                        gender="Female",
                        mobile_number="9876543211",
                        email="t3m@rgmcet.edu.in",
                        cgpa=8.7,
                        section="A1",
                        group_name="Group A",
                        github_url="https://github.com/test3m",
                        linkedin_url="https://linkedin.com/in/test3m",
                    ),
                    TeamMember(
                        team_id=team_2.id,
                        student_id=s_second.id,
                        member_order=1,
                        is_leader=True,
                        student_name=s_second.name,
                        registration_number=s_second.registration_number,
                        gender="Male",
                        mobile_number="9876543212",
                        email="t2l@rgmcet.edu.in",
                        cgpa=8.2,
                        section="A2",
                        group_name="Group A",
                        github_url="https://github.com/test2l",
                        linkedin_url="https://linkedin.com/in/test2l",
                    ),
                    TeamMember(
                        team_id=team_2.id,
                        student_id=s_second_m2.id,
                        member_order=2,
                        is_leader=False,
                        student_name=s_second_m2.name,
                        registration_number=s_second_m2.registration_number,
                        gender="Female",
                        mobile_number="9876543213",
                        email="t2m@rgmcet.edu.in",
                        cgpa=8.4,
                        section="A2",
                        group_name="Group A",
                        github_url="https://github.com/test2m",
                        linkedin_url="https://linkedin.com/in/test2m",
                    ),
                ]
            )
            db.commit()
            fac_a_id = fac_a.id
            fac_b_id = fac_b.id
            team_3_id = team_3.id
            team_2_id = team_2.id

        def override_get_db():
            db = TestingSessionLocal()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        try:
            with TestClient(app) as client:
                # 1. Both 24CSE and 25CSE leaders select Faculty A
                for reg, dob in [("24091A0501", "10/05/2005"), ("25091A0501", "15/04/2006")]:
                    s_login = client.post(
                        "/api/auth/student/login",
                        json={"registration_number": reg, "password": dob},
                    )
                    assert s_login.status_code == 200, s_login.text
                    s_hdr = {"Authorization": f"Bearer {s_login.json()['access_token']}"}
                    sel = client.post(
                        "/api/teams/faculty-guide",
                        headers=s_hdr,
                        json={"faculty_id": fac_a_id, "meeting_confirmed": True},
                    )
                    assert sel.status_code == 201, sel.text
                    assert sel.json()["selection"]["faculty_id"] == fac_a_id
                    assert sel.json()["selection"]["approval_status"] == "PENDING"

                    # Duplicate selection must be rejected
                    dup = client.post(
                        "/api/teams/faculty-guide",
                        headers=s_hdr,
                        json={"faculty_id": fac_b_id, "meeting_confirmed": True},
                    )
                    assert dup.status_code == 409

                # 2. Verify allocations in DB
                with TestingSessionLocal() as db:
                    allocs = (
                        db.query(FacultyTeamAllocation)
                        .filter(FacultyTeamAllocation.faculty_id == fac_a_id)
                        .all()
                    )
                    assert {a.team_id for a in allocs} == {team_3_id, team_2_id}

                # 3. Faculty A logs in & sees both 24CSE and 25CSE teams
                fa_login = client.post(
                    "/api/auth/faculty/login",
                    json={"username": "fac_a@rgmcet.edu.in", "password": "rgm@123"},
                )
                assert fa_login.status_code == 200, fa_login.text
                fa_hdr = {"Authorization": f"Bearer {fa_login.json()['access_token']}"}

                fa_dash = client.get("/api/faculty/dashboard", headers=fa_hdr)
                assert fa_dash.status_code == 200, fa_dash.text
                dash_nums = {t["team_number"] for t in fa_dash.json()["allocated_teams"]}
                assert dash_nums == {"24CSE091", "25CSE091"}

                fa_teams = client.get("/api/faculty/my-teams", headers=fa_hdr)
                assert fa_teams.status_code == 200, fa_teams.text
                assert {t["team_number"] for t in fa_teams.json()} == {"24CSE091", "25CSE091"}

                # 4. Faculty B logs in & sees 0 teams + cannot access Faculty A's team detail
                fb_login = client.post(
                    "/api/auth/faculty/login",
                    json={"username": "fac_b@rgmcet.edu.in", "password": "rgm@123"},
                )
                assert fb_login.status_code == 200, fb_login.text
                fb_hdr = {"Authorization": f"Bearer {fb_login.json()['access_token']}"}

                fb_teams = client.get("/api/faculty/my-teams", headers=fb_hdr)
                assert fb_teams.status_code == 200
                assert fb_teams.json() == []

                fb_detail = client.get(f"/api/faculty/my-teams/{team_3_id}", headers=fb_hdr)
                assert fb_detail.status_code in (403, 404)

                # 5. Admin clears all faculty allocations
                settings = get_settings()
                ad_login = client.post(
                    "/api/auth/admin/login",
                    json={
                        "username": settings.DEFAULT_ADMIN_USERNAME,
                        "password": settings.DEFAULT_ADMIN_PASSWORD,
                    },
                )
                assert ad_login.status_code == 200, ad_login.text
                ad_hdr = {"Authorization": f"Bearer {ad_login.json()['access_token']}"}

                cleared = client.post(
                    "/api/admin/faculty/allocations/clear-all",
                    headers=ad_hdr,
                    json={"confirm_text": "CLEAR ALL ALLOCATIONS", "reason": "Reassign test"},
                )
                assert cleared.status_code == 200, cleared.text
                assert cleared.json()["cleared_count"] == 2

                # Faculty A no longer sees cleared teams
                fa_after_clear = client.get("/api/faculty/my-teams", headers=fa_hdr)
                assert fa_after_clear.status_code == 200
                assert fa_after_clear.json() == []

                # 6. Student re-selects Faculty B -> Faculty B sees team, Faculty A does not
                s_login = client.post(
                    "/api/auth/student/login",
                    json={"registration_number": "24091A0501", "password": "10/05/2005"},
                )
                s_hdr = {"Authorization": f"Bearer {s_login.json()['access_token']}"}
                reselect = client.post(
                    "/api/teams/faculty-guide",
                    headers=s_hdr,
                    json={"faculty_id": fac_b_id, "meeting_confirmed": True},
                )
                assert reselect.status_code == 201, reselect.text

                assert [
                    t["team_number"]
                    for t in client.get("/api/faculty/my-teams", headers=fb_hdr).json()
                ] == ["24CSE091"]
                assert client.get("/api/faculty/my-teams", headers=fa_hdr).json() == []
        finally:
            app.dependency_overrides.clear()
    finally:
        engine.dispose()


def test_faculty_approve_reject_authorization_and_reassignment():
    engine, TestingSessionLocal = _build_sqlite_client()
    try:
        with TestingSessionLocal() as db:
            ensure_seed_data(db)
            cfg = db.query(PortalServerConfig).filter(PortalServerConfig.id == 1).first()
            cfg.faculty_selection_status = "RUNNING"

            fac_a = Faculty(
                faculty_code="FAC901",
                original_serial_number=1,
                name="Dr. Faculty Alpha",
                designation="Professor",
                department="CSE",
                ii_year_capacity=10,
                iii_year_capacity=10,
                max_teams=10,
                is_eligible_for_selection=True,
                status="Active",
            )
            fac_b = Faculty(
                faculty_code="FAC902",
                original_serial_number=2,
                name="Dr. Faculty Gamma",
                designation="Assoc. Professor",
                department="CSE",
                ii_year_capacity=10,
                iii_year_capacity=10,
                max_teams=10,
                is_eligible_for_selection=True,
                status="Active",
            )
            db.add_all([fac_a, fac_b])
            db.flush()

            db.add_all(
                [
                    FacultyAccount(
                        faculty_id=fac_a.id,
                        faculty_name=fac_a.name,
                        username="alpha@rgmcet.edu.in",
                        password_hash=hash_secret("rgm@123"),
                        role="faculty",
                        is_active=True,
                        must_change_password=False,
                    ),
                    FacultyAccount(
                        faculty_id=fac_b.id,
                        faculty_name=fac_b.name,
                        username="gamma@rgmcet.edu.in",
                        password_hash=hash_secret("rgm@123"),
                        role="faculty",
                        is_active=True,
                        must_change_password=False,
                    ),
                ]
            )

            leader = Student(
                registration_number="24091A0511",
                name="Approval Leader",
                gender="Male",
                date_of_birth=date(2005, 3, 12),
                password_hash=hash_secret("12/03/2005"),
                section="A1",
                cgpa=8.8,
            )
            member = Student(
                registration_number="24091A0512",
                name="Approval Member",
                gender="Female",
                date_of_birth=date(2005, 8, 19),
                password_hash=hash_secret("19/08/2005"),
                section="A1",
                cgpa=8.9,
            )
            db.add_all([leader, member])
            db.flush()

            team = Team(
                team_number="24CSE099",
                group_name="Group A",
                team_size=2,
                leader_student_id=leader.id,
                is_locked=True,
            )
            db.add(team)
            db.flush()

            db.add_all(
                [
                    TeamMember(
                        team_id=team.id,
                        student_id=leader.id,
                        member_order=1,
                        is_leader=True,
                        student_name=leader.name,
                        registration_number=leader.registration_number,
                        gender="Male",
                        mobile_number="9876543301",
                        email="ap1@rgmcet.edu.in",
                        cgpa=8.8,
                        section="A1",
                        group_name="Group A",
                        github_url="https://github.com/ap1",
                        linkedin_url="https://linkedin.com/in/ap1",
                    ),
                    TeamMember(
                        team_id=team.id,
                        student_id=member.id,
                        member_order=2,
                        is_leader=False,
                        student_name=member.name,
                        registration_number=member.registration_number,
                        gender="Female",
                        mobile_number="9876543302",
                        email="ap2@rgmcet.edu.in",
                        cgpa=8.9,
                        section="A1",
                        group_name="Group A",
                        github_url="https://github.com/ap2",
                        linkedin_url="https://linkedin.com/in/ap2",
                    ),
                ]
            )
            db.commit()
            fac_a_id = fac_a.id
            fac_b_id = fac_b.id
            team_id = team.id

        def override_get_db():
            db = TestingSessionLocal()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        try:
            with TestClient(app) as client:
                s_hdr = {
                    "Authorization": f"Bearer {client.post('/api/auth/student/login', json={'registration_number': '24091A0511', 'password': '12/03/2005'}).json()['access_token']}"
                }
                fa_hdr = {
                    "Authorization": f"Bearer {client.post('/api/auth/faculty/login', json={'username': 'alpha@rgmcet.edu.in', 'password': 'rgm@123'}).json()['access_token']}"
                }
                fb_hdr = {
                    "Authorization": f"Bearer {client.post('/api/auth/faculty/login', json={'username': 'gamma@rgmcet.edu.in', 'password': 'rgm@123'}).json()['access_token']}"
                }
                settings = get_settings()
                ad_hdr = {
                    "Authorization": f"Bearer {client.post('/api/auth/admin/login', json={'username': settings.DEFAULT_ADMIN_USERNAME, 'password': settings.DEFAULT_ADMIN_PASSWORD}).json()['access_token']}"
                }

                # Select Faculty A -> PENDING, project title locked
                sel = client.post(
                    "/api/teams/faculty-guide",
                    headers=s_hdr,
                    json={"faculty_id": fac_a_id, "meeting_confirmed": True},
                )
                assert sel.status_code == 201
                locked_title = client.post(
                    "/api/student/my-team/project-title",
                    headers=s_hdr,
                    json={"title": "Blocked Until Approved"},
                )
                assert locked_title.status_code == 403

                # Unassigned Faculty B cannot approve or reject
                assert (
                    client.post(f"/api/faculty/my-teams/{team_id}/approve", headers=fb_hdr).status_code
                    == 403
                )
                assert (
                    client.post(
                        f"/api/faculty/my-teams/{team_id}/reject",
                        headers=fb_hdr,
                        json={"rejection_reason": "Not my team"},
                    ).status_code
                    == 403
                )

                # Reject requires mandatory reason
                bad_reject = client.post(
                    f"/api/faculty/my-teams/{team_id}/reject",
                    headers=fa_hdr,
                    json={"rejection_reason": "  "},
                )
                assert bad_reject.status_code == 422

                # Faculty A rejects -> Student sees REJECTED + reason, title still locked
                rej = client.post(
                    f"/api/faculty/my-teams/{team_id}/reject",
                    headers=fa_hdr,
                    json={"rejection_reason": "Please meet with revised problem statement."},
                )
                assert rej.status_code == 200, rej.text
                assert rej.json()["approval_status"] == "REJECTED"

                # Duplicate decision prevented
                assert (
                    client.post(f"/api/faculty/my-teams/{team_id}/approve", headers=fa_hdr).status_code
                    == 409
                )

                guide_status = client.get("/api/teams/faculty-guide", headers=s_hdr).json()
                assert guide_status["selection"]["approval_status"] == "REJECTED"
                assert "revised problem statement" in guide_status["selection"]["rejection_reason"]
                assert (
                    client.post(
                        "/api/student/my-team/project-title",
                        headers=s_hdr,
                        json={"title": "Still Blocked"},
                    ).status_code
                    == 403
                )

                # Admin reassigns to Faculty B -> approval_status resets to PENDING so Faculty B reviews again
                reassign = client.put(
                    f"/api/admin/faculty/allocations/{team_id}/reassign",
                    headers=ad_hdr,
                    json={"new_faculty_id": fac_b_id, "reason": "Workload rebalance"},
                )
                assert reassign.status_code == 200, reassign.text

                fb_teams = client.get("/api/faculty/my-teams", headers=fb_hdr).json()
                assert len(fb_teams) == 1
                assert fb_teams[0]["approval_status"] == "PENDING"

                # Faculty B approves -> Student sees APPROVED & can submit project title
                app_res = client.post(f"/api/faculty/my-teams/{team_id}/approve", headers=fb_hdr)
                assert app_res.status_code == 200, app_res.text
                assert app_res.json()["approval_status"] == "APPROVED"

                guide_after = client.get("/api/teams/faculty-guide", headers=s_hdr).json()
                assert guide_after["selection"]["approval_status"] == "APPROVED"

                ok_title = client.post(
                    "/api/student/my-team/project-title",
                    headers=s_hdr,
                    json={"title": "AI Driven Smart Campus"},
                )
                assert ok_title.status_code in (200, 201), ok_title.text
        finally:
            app.dependency_overrides.clear()
    finally:
        engine.dispose()
