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


def test_team_leader_only_permissions():
    engine, TestingSessionLocal = _build_sqlite_client()
    try:
        with TestingSessionLocal() as db:
            ensure_seed_data(db)
            cfg = db.query(PortalServerConfig).filter(PortalServerConfig.id == 1).first()
            cfg.faculty_selection_status = "RUNNING"

            fac = Faculty(
                faculty_code="FAC950",
                original_serial_number=1,
                name="Dr. Leader Permission Faculty",
                designation="Professor",
                department="CSE",
                ii_year_capacity=12,
                iii_year_capacity=12,
                max_teams=10,
                is_eligible_for_selection=True,
                status="Active",
            )
            db.add(fac)

            s_leader = Student(
                registration_number="24091A0531",
                name="Leader Student",
                gender="Male",
                date_of_birth=date(2005, 1, 10),
                password_hash=hash_secret("10/01/2005"),
                section="A1",
                cgpa=8.5,
            )
            s_member = Student(
                registration_number="24091A0532",
                name="Member Student",
                gender="Female",
                date_of_birth=date(2005, 2, 11),
                password_hash=hash_secret("11/02/2005"),
                section="A1",
                cgpa=8.6,
            )
            s_extra1 = Student(
                registration_number="24091A0533",
                name="Extra Student One",
                gender="Male",
                date_of_birth=date(2005, 3, 12),
                password_hash=hash_secret("12/03/2005"),
                section="A1",
                cgpa=8.7,
            )
            s_extra2 = Student(
                registration_number="24091A0534",
                name="Extra Student Two",
                gender="Female",
                date_of_birth=date(2005, 4, 13),
                password_hash=hash_secret("13/04/2005"),
                section="A1",
                cgpa=8.8,
            )
            s_extra3 = Student(
                registration_number="24091A0535",
                name="Extra Student Three",
                gender="Male",
                date_of_birth=date(2005, 5, 14),
                password_hash=hash_secret("14/05/2005"),
                section="A1",
                cgpa=8.9,
            )
            db.add_all([s_leader, s_member, s_extra1, s_extra2, s_extra3])
            db.flush()

            team = Team(
                team_number="24CSE095",
                group_name="Group A",
                team_size=2,
                leader_student_id=s_leader.id,
                is_locked=True,
            )
            db.add(team)
            db.flush()

            m1 = TeamMember(
                team_id=team.id,
                student_id=s_leader.id,
                member_order=1,
                is_leader=True,
                student_name=s_leader.name,
                registration_number=s_leader.registration_number,
                gender="Male",
                mobile_number="9876543401",
                email="lp1@rgmcet.edu.in",
                cgpa=8.5,
                section="A1",
                group_name="Group A",
                github_url="https://github.com/lp1",
                linkedin_url="https://linkedin.com/in/lp1",
            )
            m2 = TeamMember(
                team_id=team.id,
                student_id=s_member.id,
                member_order=2,
                is_leader=False,
                student_name=s_member.name,
                registration_number=s_member.registration_number,
                gender="Female",
                mobile_number="9876543402",
                email="lp2@rgmcet.edu.in",
                cgpa=8.6,
                section="A1",
                group_name="Group A",
                github_url="https://github.com/lp2",
                linkedin_url="https://linkedin.com/in/lp2",
            )
            db.add_all([m1, m2])
            db.commit()
            fac_id = fac.id
            m2_id = m2.id

        def override_get_db():
            db = TestingSessionLocal()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        try:
            with TestClient(app) as client:
                l_hdr = {
                    "Authorization": f"Bearer {client.post('/api/auth/student/login', json={'registration_number': '24091A0531', 'password': '10/01/2005'}).json()['access_token']}"
                }
                m_hdr = {
                    "Authorization": f"Bearer {client.post('/api/auth/student/login', json={'registration_number': '24091A0532', 'password': '11/02/2005'}).json()['access_token']}"
                }

                # 1. Non-leader can view faculty-guide status, but CANNOT select faculty
                assert client.get("/api/teams/faculty-guide", headers=m_hdr).status_code == 200
                assert (
                    client.post(
                        "/api/teams/faculty-guide",
                        headers=m_hdr,
                        json={"faculty_id": fac_id, "meeting_confirmed": True},
                    ).status_code
                    == 403
                )

                # 2. Leader CAN select faculty
                sel = client.post(
                    "/api/teams/faculty-guide",
                    headers=l_hdr,
                    json={"faculty_id": fac_id, "meeting_confirmed": True},
                )
                assert sel.status_code == 201, sel.text

                # 3. Non-leader CANNOT add members
                assert (
                    client.post(
                        "/api/student/my-team/members",
                        headers=m_hdr,
                        json={
                            "registration_number": "24091A0533",
                            "mobile_number": "9876543403",
                            "email": "lp3@rgmcet.edu.in",
                            "github_url": "https://github.com/lp3",
                            "linkedin_url": "https://linkedin.com/in/lp3",
                        },
                    ).status_code
                    == 403
                )

                # 4. Leader CAN add members up to 4, duplicate rejected, 5th rejected
                add3 = client.post(
                    "/api/student/my-team/members",
                    headers=l_hdr,
                    json={
                        "registration_number": "24091A0533",
                        "mobile_number": "9876543403",
                        "email": "lp3@rgmcet.edu.in",
                        "github_url": "https://github.com/lp3",
                        "linkedin_url": "https://linkedin.com/in/lp3",
                    },
                )
                assert add3.status_code == 201, add3.text
                assert add3.json()["team_size"] == 3

                # Duplicate reg_no rejected
                dup = client.post(
                    "/api/student/my-team/members",
                    headers=l_hdr,
                    json={
                        "registration_number": "24091A0533",
                        "mobile_number": "9876543409",
                        "email": "lp9@rgmcet.edu.in",
                        "github_url": "https://github.com/lp9",
                        "linkedin_url": "https://linkedin.com/in/lp9",
                    },
                )
                assert dup.status_code == 409

                add4 = client.post(
                    "/api/student/my-team/members",
                    headers=l_hdr,
                    json={
                        "registration_number": "24091A0534",
                        "mobile_number": "9876543404",
                        "email": "lp4@rgmcet.edu.in",
                        "github_url": "https://github.com/lp4",
                        "linkedin_url": "https://linkedin.com/in/lp4",
                    },
                )
                assert add4.status_code == 201, add4.text
                assert add4.json()["team_size"] == 4

                # Max size 4 reached -> 5th rejected
                add5 = client.post(
                    "/api/student/my-team/members",
                    headers=l_hdr,
                    json={
                        "registration_number": "24091A0535",
                        "mobile_number": "9876543405",
                        "email": "lp5@rgmcet.edu.in",
                        "github_url": "https://github.com/lp5",
                        "linkedin_url": "https://linkedin.com/in/lp5",
                    },
                )
                assert add5.status_code == 409

                # 5. Non-leader CANNOT edit member contact details
                assert (
                    client.put(
                        "/api/student/my-team/contact",
                        headers=m_hdr,
                        json={
                            "member_id": m2_id,
                            "mobile_number": "9876543499",
                            "email": "lp2_new@rgmcet.edu.in",
                            "github_url": "https://github.com/lp2new",
                            "linkedin_url": "https://linkedin.com/in/lp2new",
                        },
                    ).status_code
                    == 403
                )

                # 6. Leader CAN edit member 2's permitted contact details
                upd = client.put(
                    "/api/student/my-team/contact",
                    headers=l_hdr,
                    json={
                        "member_id": m2_id,
                        "mobile_number": "9876543499",
                        "email": "lp2_new@rgmcet.edu.in",
                        "github_url": "https://github.com/lp2new",
                        "linkedin_url": "https://linkedin.com/in/lp2new",
                    },
                )
                assert upd.status_code == 200, upd.text
                updated_m2 = next(m for m in upd.json()["members"] if m["id"] == m2_id)
                assert updated_m2["mobile_number"] == "9876543499"
                assert updated_m2["email"] == "lp2_new@rgmcet.edu.in"
        finally:
            app.dependency_overrides.clear()
    finally:
        engine.dispose()


def test_shared_team_updates_visible_to_all_members():
    engine, TestingSessionLocal = _build_sqlite_client()
    try:
        with TestingSessionLocal() as db:
            ensure_seed_data(db)
            cfg = db.query(PortalServerConfig).filter(PortalServerConfig.id == 1).first()
            cfg.faculty_selection_status = "RUNNING"

            fac = Faculty(
                faculty_code="FAC960",
                original_serial_number=1,
                name="Dr. Shared Sync Faculty",
                designation="Professor",
                department="CSE",
                ii_year_capacity=12,
                iii_year_capacity=12,
                max_teams=10,
                is_eligible_for_selection=True,
                status="Active",
            )
            db.add(fac)
            db.flush()
            db.add(
                FacultyAccount(
                    faculty_id=fac.id,
                    faculty_name=fac.name,
                    username="shared_fac@rgmcet.edu.in",
                    password_hash=hash_secret("rgm@123"),
                    role="faculty",
                    is_active=True,
                    must_change_password=False,
                )
            )

            s_leader = Student(
                registration_number="24091A0541",
                name="Shared Leader",
                gender="Male",
                date_of_birth=date(2005, 1, 15),
                password_hash=hash_secret("15/01/2005"),
                section="A1",
                cgpa=8.5,
            )
            s_member2 = Student(
                registration_number="24091A0542",
                name="Shared Member Two",
                gender="Female",
                date_of_birth=date(2005, 2, 16),
                password_hash=hash_secret("16/02/2005"),
                section="A1",
                cgpa=8.6,
            )
            s_member3 = Student(
                registration_number="24091A0543",
                name="Shared Member Three",
                gender="Male",
                date_of_birth=date(2005, 3, 17),
                password_hash=hash_secret("17/03/2005"),
                section="A1",
                cgpa=8.7,
            )
            db.add_all([s_leader, s_member2, s_member3])
            db.flush()

            team = Team(
                team_number="24CSE096",
                group_name="Group A",
                team_size=2,
                leader_student_id=s_leader.id,
                is_locked=True,
            )
            db.add(team)
            db.flush()

            m1 = TeamMember(
                team_id=team.id,
                student_id=s_leader.id,
                member_order=1,
                is_leader=True,
                student_name=s_leader.name,
                registration_number=s_leader.registration_number,
                gender="Male",
                mobile_number="9876543501",
                email="sh1@rgmcet.edu.in",
                cgpa=8.5,
                section="A1",
                group_name="Group A",
                github_url="https://github.com/sh1",
                linkedin_url="https://linkedin.com/in/sh1",
            )
            m2 = TeamMember(
                team_id=team.id,
                student_id=s_member2.id,
                member_order=2,
                is_leader=False,
                student_name=s_member2.name,
                registration_number=s_member2.registration_number,
                gender="Female",
                mobile_number="9876543502",
                email="sh2@rgmcet.edu.in",
                cgpa=8.6,
                section="A1",
                group_name="Group A",
                github_url="https://github.com/sh2",
                linkedin_url="https://linkedin.com/in/sh2",
            )
            db.add_all([m1, m2])
            db.commit()
            fac_id = fac.id
            team_id = team.id
            m2_id = m2.id

        def override_get_db():
            db = TestingSessionLocal()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        try:
            with TestClient(app) as client:
                l_hdr = {
                    "Authorization": f"Bearer {client.post('/api/auth/student/login', json={'registration_number': '24091A0541', 'password': '15/01/2005'}).json()['access_token']}"
                }
                m2_hdr = {
                    "Authorization": f"Bearer {client.post('/api/auth/student/login', json={'registration_number': '24091A0542', 'password': '16/02/2005'}).json()['access_token']}"
                }
                fac_hdr = {
                    "Authorization": f"Bearer {client.post('/api/auth/faculty/login', json={'username': 'shared_fac@rgmcet.edu.in', 'password': 'rgm@123'}).json()['access_token']}"
                }

                # 1. Leader selects faculty -> visible to Member 2
                assert (
                    client.post(
                        "/api/teams/faculty-guide",
                        headers=l_hdr,
                        json={"faculty_id": fac_id, "meeting_confirmed": True},
                    ).status_code
                    == 201
                )
                m2_guide = client.get("/api/teams/faculty-guide", headers=m2_hdr).json()
                assert m2_guide["selection"]["faculty_name"] == "Dr. Shared Sync Faculty"
                assert m2_guide["selection"]["approval_status"] == "PENDING"

                # 2. Leader adds Member 3 -> visible to Leader, Member 2, and Member 3 after login
                assert (
                    client.post(
                        "/api/student/my-team/members",
                        headers=l_hdr,
                        json={
                            "registration_number": "24091A0543",
                            "mobile_number": "9876543503",
                            "email": "sh3@rgmcet.edu.in",
                            "github_url": "https://github.com/sh3",
                            "linkedin_url": "https://linkedin.com/in/sh3",
                        },
                    ).status_code
                    == 201
                )
                m3_hdr = {
                    "Authorization": f"Bearer {client.post('/api/auth/student/login', json={'registration_number': '24091A0543', 'password': '17/03/2005'}).json()['access_token']}"
                }
                for hdr in (l_hdr, m2_hdr, m3_hdr):
                    my_team = client.get("/api/student/my-team", headers=hdr).json()
                    assert my_team["team"]["team_size"] == 3
                    assert len(my_team["team"]["members"]) == 3
                    assert my_team["team"]["allocated_faculty_name"] == "Dr. Shared Sync Faculty"

                # 3. Leader edits Member 2's contact -> visible to all 3 members
                assert (
                    client.put(
                        "/api/student/my-team/contact",
                        headers=l_hdr,
                        json={
                            "member_id": m2_id,
                            "mobile_number": "9876543599",
                            "email": "sh2_updated@rgmcet.edu.in",
                            "github_url": "https://github.com/sh2updated",
                            "linkedin_url": "https://linkedin.com/in/sh2updated",
                        },
                    ).status_code
                    == 200
                )
                for hdr in (l_hdr, m2_hdr, m3_hdr):
                    members = client.get("/api/student/my-team", headers=hdr).json()["team"]["members"]
                    upd_m2 = next(m for m in members if m["id"] == m2_id)
                    assert upd_m2["mobile_number"] == "9876543599"
                    assert upd_m2["email"] == "sh2_updated@rgmcet.edu.in"

                # 4. Faculty approves team -> visible to all 3 members -> Leader submits project title -> visible to all 3
                assert client.post(f"/api/faculty/my-teams/{team_id}/approve", headers=fac_hdr).status_code == 200
                assert (
                    client.post(
                        "/api/student/my-team/project-title",
                        headers=l_hdr,
                        json={"title": "Shared Team Project Title"},
                    ).status_code
                    in (200, 201)
                )
                for hdr in (l_hdr, m2_hdr, m3_hdr):
                    team_data = client.get("/api/student/my-team", headers=hdr).json()["team"]
                    assert team_data["approval_status"] == "APPROVED"
                    assert team_data["project_title"]["current_title"] == "Shared Team Project Title"
        finally:
            app.dependency_overrides.clear()
    finally:
        engine.dispose()


def test_student_count_validation_and_final_acceptance():
    engine, TestingSessionLocal = _build_sqlite_client()
    try:
        with TestingSessionLocal() as db:
            ensure_seed_data(db)
            cfg = db.query(PortalServerConfig).filter(PortalServerConfig.id == 1).first()
            cfg.faculty_selection_status = "RUNNING"

            # Faculty expects 5 III-Year students total (e.g., 1 team of 2 + 1 team of 3)
            fac = Faculty(
                faculty_code="FAC970",
                original_serial_number=1,
                name="Dr. Count Validation Faculty",
                designation="Professor",
                department="CSE",
                ii_year_capacity=0,
                iii_year_capacity=5,
                max_teams=10,
                is_eligible_for_selection=True,
                status="Active",
            )
            db.add(fac)
            db.flush()
            db.add(
                FacultyAccount(
                    faculty_id=fac.id,
                    faculty_name=fac.name,
                    username="count_fac@rgmcet.edu.in",
                    password_hash=hash_secret("rgm@123"),
                    role="faculty",
                    is_active=True,
                    must_change_password=False,
                )
            )

            # Create 3 teams: T1 (2 members), T2 (3 members), T3 (2 members) -> total 7 > expected 5
            students = []
            specs = [
                ("24091A0601", "T1 Leader", "Male", "10/01/2005"),
                ("24091A0602", "T1 Member", "Female", "11/01/2005"),
                ("24091A0603", "T2 Leader", "Male", "12/01/2005"),
                ("24091A0604", "T2 Member 2", "Female", "13/01/2005"),
                ("24091A0605", "T2 Member 3", "Male", "14/01/2005"),
                ("24091A0606", "T3 Leader", "Female", "15/01/2005"),
                ("24091A0607", "T3 Member", "Male", "16/01/2005"),
            ]
            for reg, name, gender, dob in specs:
                d, m, y = [int(x) for x in dob.split("/")]
                st = Student(
                    registration_number=reg,
                    name=name,
                    gender=gender,
                    date_of_birth=date(y, m, d),
                    password_hash=hash_secret(dob),
                    section="A1",
                    cgpa=8.5,
                )
                students.append(st)
            db.add_all(students)
            db.flush()

            t1 = Team(team_number="24CSE101", group_name="Group A", team_size=2, leader_student_id=students[0].id, is_locked=True)
            t2 = Team(team_number="24CSE102", group_name="Group A", team_size=3, leader_student_id=students[2].id, is_locked=True)
            t3 = Team(team_number="24CSE103", group_name="Group A", team_size=2, leader_student_id=students[5].id, is_locked=True)
            db.add_all([t1, t2, t3])
            db.flush()

            member_defs = [
                (t1.id, students[0], 1, True),
                (t1.id, students[1], 2, False),
                (t2.id, students[2], 1, True),
                (t2.id, students[3], 2, False),
                (t2.id, students[4], 3, False),
                (t3.id, students[5], 1, True),
                (t3.id, students[6], 2, False),
            ]
            for idx, (tid, st, order, is_ldr) in enumerate(member_defs, start=1):
                db.add(
                    TeamMember(
                        team_id=tid,
                        student_id=st.id,
                        member_order=order,
                        is_leader=is_ldr,
                        student_name=st.name,
                        registration_number=st.registration_number,
                        gender=st.gender,
                        mobile_number=f"987654400{idx}",
                        email=f"cv{idx}@rgmcet.edu.in",
                        cgpa=8.5,
                        section="A1",
                        group_name="Group A",
                        github_url=f"https://github.com/cv{idx}",
                        linkedin_url=f"https://linkedin.com/in/cv{idx}",
                    )
                )
            db.commit()
            fac_id = fac.id
            t1_id, t2_id, t3_id = t1.id, t2.id, t3.id

        def override_get_db():
            db = TestingSessionLocal()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        try:
            with TestClient(app) as client:
                # 1. All 3 teams (7 students > expected 5) can select Faculty without being blocked
                for reg, dob in [("24091A0601", "10/01/2005"), ("24091A0603", "12/01/2005"), ("24091A0606", "15/01/2005")]:
                    tok = client.post("/api/auth/student/login", json={"registration_number": reg, "password": dob}).json()["access_token"]
                    sel = client.post(
                        "/api/teams/faculty-guide",
                        headers={"Authorization": f"Bearer {tok}"},
                        json={"faculty_id": fac_id, "meeting_confirmed": True},
                    )
                    assert sel.status_code == 201, sel.text

                fac_hdr = {
                    "Authorization": f"Bearer {client.post('/api/auth/faculty/login', json={'username': 'count_fac@rgmcet.edu.in', 'password': 'rgm@123'}).json()['access_token']}"
                }
                settings = get_settings()
                ad_hdr = {
                    "Authorization": f"Bearer {client.post('/api/auth/admin/login', json={'username': settings.DEFAULT_ADMIN_USERNAME, 'password': settings.DEFAULT_ADMIN_PASSWORD}).json()['access_token']}"
                }

                # 2. Final accept blocked while teams are pending
                assert client.post("/api/faculty/my-teams/final-accept", headers=fac_hdr).status_code == 409

                # 3. Approve all 3 teams -> actual 7 > expected 5 -> final accept blocked
                assert client.post(f"/api/faculty/my-teams/{t1_id}/approve", headers=fac_hdr).status_code == 200
                assert client.post(f"/api/faculty/my-teams/{t2_id}/approve", headers=fac_hdr).status_code == 200
                assert client.post(f"/api/faculty/my-teams/{t3_id}/approve", headers=fac_hdr).status_code == 200

                dash_over = client.get("/api/faculty/dashboard", headers=fac_hdr).json()
                assert dash_over["count_validation"]["expected_student_count"] == 5
                assert dash_over["count_validation"]["actual_student_count"] == 7
                assert dash_over["count_validation"]["difference"] == 2
                assert dash_over["count_validation"]["can_final_accept"] is False

                over_res = client.post("/api/faculty/my-teams/final-accept", headers=fac_hdr)
                assert over_res.status_code == 409
                assert "mismatch" in over_res.json()["detail"].lower()

                # Verify no team was finalized when validation failed
                assert all(not t["is_final_accepted"] for t in dash_over["allocated_teams"])

                # 4. Now test exact match: reject T3 (via admin unallocate + reselect & reject) so approved = T1 (2) + T2 (3) = 5
                assert (
                    client.delete(
                        f"/api/admin/faculty/allocations/{t3_id}",
                        headers=ad_hdr,
                    ).status_code
                    == 200
                )
                tok3 = client.post("/api/auth/student/login", json={"registration_number": "24091A0606", "password": "15/01/2005"}).json()["access_token"]
                assert (
                    client.post(
                        "/api/teams/faculty-guide",
                        headers={"Authorization": f"Bearer {tok3}"},
                        json={"faculty_id": fac_id, "meeting_confirmed": True},
                    ).status_code
                    == 201
                )
                assert (
                    client.post(
                        f"/api/faculty/my-teams/{t3_id}/reject",
                        headers=fac_hdr,
                        json={"rejection_reason": "Exceeds allocated student count"},
                    ).status_code
                    == 200
                )

                dash_match = client.get("/api/faculty/dashboard", headers=fac_hdr).json()
                assert dash_match["count_validation"]["expected_student_count"] == 5
                assert dash_match["count_validation"]["actual_student_count"] == 5
                assert dash_match["count_validation"]["difference"] == 0
                assert dash_match["count_validation"]["can_final_accept"] is True

                # 5. Final accept succeeds
                final_res = client.post("/api/faculty/my-teams/final-accept", headers=fac_hdr)
                assert final_res.status_code == 200, final_res.text
                assert final_res.json()["final_accepted_teams_count"] == 2
                assert final_res.json()["actual_student_count"] == 5

                # Duplicate final acceptance prevented
                assert client.post("/api/faculty/my-teams/final-accept", headers=fac_hdr).status_code == 409

                # 6. Admin Portal sync shows expected=5, actual=5, diff=0, P=0/A=2/R=1, final_accepted=True
                ad_facs = client.get("/api/admin/faculty", headers=ad_hdr).json()
                fac_row = next(f for f in ad_facs if f["id"] == fac_id)
                assert fac_row["expected_student_count"] == 5
                assert fac_row["actual_student_count"] == 5
                assert fac_row["student_count_difference"] == 0
                assert fac_row["pending_teams_count"] == 0
                assert fac_row["approved_teams_count"] == 2
                assert fac_row["rejected_teams_count"] == 1
                assert fac_row["final_accepted"] is True
        finally:
            app.dependency_overrides.clear()
    finally:
        engine.dispose()


def test_year_wise_admin_student_allocations_and_validation():
    engine, TestingSessionLocal = _build_sqlite_client()
    try:
        with TestingSessionLocal() as db:
            ensure_seed_data(db)
            cfg = db.query(PortalServerConfig).filter(PortalServerConfig.id == 1).first()
            cfg.faculty_selection_status = "RUNNING"

            fac = Faculty(
                faculty_code="FAC980",
                original_serial_number=1,
                name="Dr. Year-Wise Allocation Faculty",
                designation="Professor",
                department="CSE",
                ii_year_capacity=0,
                iii_year_capacity=0,
                max_teams=10,
                is_eligible_for_selection=True,
                status="Active",
            )
            db.add(fac)
            db.flush()
            db.add(
                FacultyAccount(
                    faculty_id=fac.id,
                    faculty_name=fac.name,
                    username="year_alloc@rgmcet.edu.in",
                    password_hash=hash_secret("rgm@123"),
                    role="faculty",
                    is_active=True,
                    must_change_password=False,
                )
            )

            # 2 Second Year (25CSE) students + 2 Third Year (24CSE) students
            s_ii_1 = Student(
                registration_number="25091A0701",
                name="II Year Leader",
                gender="Male",
                date_of_birth=date(2006, 1, 10),
                password_hash=hash_secret("10/01/2006"),
                year="II Year",
                semester="II-II",
                section="A1",
                cgpa=8.5,
            )
            s_ii_2 = Student(
                registration_number="25091A0702",
                name="II Year Member",
                gender="Female",
                date_of_birth=date(2006, 2, 11),
                password_hash=hash_secret("11/02/2006"),
                year="II Year",
                semester="II-II",
                section="A1",
                cgpa=8.6,
            )
            s_iii_1 = Student(
                registration_number="24091A0701",
                name="III Year Leader",
                gender="Male",
                date_of_birth=date(2005, 3, 12),
                password_hash=hash_secret("12/03/2005"),
                year="III Year",
                semester="III-II",
                section="A1",
                cgpa=8.7,
            )
            s_iii_2 = Student(
                registration_number="24091A0702",
                name="III Year Member",
                gender="Female",
                date_of_birth=date(2005, 4, 13),
                password_hash=hash_secret("13/04/2005"),
                year="III Year",
                semester="III-II",
                section="A1",
                cgpa=8.8,
            )
            db.add_all([s_ii_1, s_ii_2, s_iii_1, s_iii_2])
            db.flush()

            t_ii = Team(team_number="25CSE110", group_name="Group A", team_size=2, leader_student_id=s_ii_1.id, is_locked=True)
            t_iii = Team(team_number="24CSE110", group_name="Group A", team_size=2, leader_student_id=s_iii_1.id, is_locked=True)
            db.add_all([t_ii, t_iii])
            db.flush()

            for tid, st, order, is_ldr, idx in [
                (t_ii.id, s_ii_1, 1, True, 1),
                (t_ii.id, s_ii_2, 2, False, 2),
                (t_iii.id, s_iii_1, 1, True, 3),
                (t_iii.id, s_iii_2, 2, False, 4),
            ]:
                db.add(
                    TeamMember(
                        team_id=tid,
                        student_id=st.id,
                        member_order=order,
                        is_leader=is_ldr,
                        student_name=st.name,
                        registration_number=st.registration_number,
                        gender=st.gender,
                        mobile_number=f"987654500{idx}",
                        email=f"yw{idx}@rgmcet.edu.in",
                        cgpa=8.5,
                        section="A1",
                        group_name="Group A",
                        github_url=f"https://github.com/yw{idx}",
                        linkedin_url=f"https://linkedin.com/in/yw{idx}",
                    )
                )
            db.commit()
            fac_id = fac.id
            t_ii_id, t_iii_id = t_ii.id, t_iii.id

        def override_get_db():
            db = TestingSessionLocal()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        try:
            with TestClient(app) as client:
                settings = get_settings()
                ad_hdr = {
                    "Authorization": f"Bearer {client.post('/api/auth/admin/login', json={'username': settings.DEFAULT_ADMIN_USERNAME, 'password': settings.DEFAULT_ADMIN_PASSWORD}).json()['access_token']}"
                }
                fac_hdr = {
                    "Authorization": f"Bearer {client.post('/api/auth/faculty/login', json={'username': 'year_alloc@rgmcet.edu.in', 'password': 'rgm@123'}).json()['access_token']}"
                }

                # 1. Admin checks available student totals (2 II Year, 2 III Year)
                summary = client.get("/api/admin/faculty/student-allocations", headers=ad_hdr).json()
                assert summary["second_year_total_students"] == 2
                assert summary["third_year_total_students"] == 2
                assert summary["total_available_students"] == 4
                assert summary["allocation_status"] == "PARTIALLY_ALLOCATED"

                # 2. Over-allocation is blocked (409)
                over = client.put(
                    f"/api/admin/faculty/{fac_id}/student-allocations",
                    headers=ad_hdr,
                    json={"ii_year_capacity": 3, "iii_year_capacity": 2},
                )
                assert over.status_code == 409

                # 3. Valid allocation (2 II Year, 2 III Year) -> FULLY_ALLOCATED
                ok = client.put(
                    f"/api/admin/faculty/{fac_id}/student-allocations",
                    headers=ad_hdr,
                    json={"ii_year_capacity": 2, "iii_year_capacity": 2},
                )
                assert ok.status_code == 200, ok.text
                assert ok.json()["allocation_status"] == "FULLY_ALLOCATED"
                assert ok.json()["total_unallocated"] == 0

                # 4. Both teams select Faculty and Faculty approves both
                for reg, dob in [("25091A0701", "10/01/2006"), ("24091A0701", "12/03/2005")]:
                    tok = client.post("/api/auth/student/login", json={"registration_number": reg, "password": dob}).json()["access_token"]
                    assert (
                        client.post(
                            "/api/teams/faculty-guide",
                            headers={"Authorization": f"Bearer {tok}"},
                            json={"faculty_id": fac_id, "meeting_confirmed": True},
                        ).status_code
                        == 201
                    )

                assert client.post(f"/api/faculty/my-teams/{t_ii_id}/approve", headers=fac_hdr).status_code == 200
                assert client.post(f"/api/faculty/my-teams/{t_iii_id}/approve", headers=fac_hdr).status_code == 200

                dash = client.get("/api/faculty/dashboard", headers=fac_hdr).json()
                cv = dash["count_validation"]
                assert cv["expected_ii_year_students"] == 2
                assert cv["actual_ii_year_students"] == 2
                assert cv["expected_iii_year_students"] == 2
                assert cv["actual_iii_year_students"] == 2
                assert cv["can_final_accept"] is True

                # 5. Final acceptance succeeds when both years match
                fin = client.post("/api/faculty/my-teams/final-accept", headers=fac_hdr)
                assert fin.status_code == 200, fin.text
                assert fin.json()["final_accepted_teams_count"] == 2
        finally:
            app.dependency_overrides.clear()
    finally:
        engine.dispose()


def test_independent_second_and_third_year_final_acceptance():
    engine, TestingSessionLocal = _build_sqlite_client()
    try:
        with TestingSessionLocal() as db:
            ensure_seed_data(db)
            cfg = db.query(PortalServerConfig).filter(PortalServerConfig.id == 1).first()
            cfg.faculty_selection_status = "RUNNING"

            fac = Faculty(
                faculty_code="FAC990",
                original_serial_number=1,
                name="Dr. Independent Year Faculty",
                designation="Professor",
                department="CSE",
                ii_year_capacity=10,
                iii_year_capacity=2,
                max_teams=10,
                is_eligible_for_selection=True,
                status="Active",
            )
            db.add(fac)
            db.flush()
            db.add(
                FacultyAccount(
                    faculty_id=fac.id,
                    faculty_name=fac.name,
                    username="indep_fac@rgmcet.edu.in",
                    password_hash=hash_secret("rgm@123"),
                    role="faculty",
                    is_active=True,
                    must_change_password=False,
                )
            )

            # Only Third Year (24CSE) team of 2 students selects & gets approved; Second Year has 0 of 10 (mismatch)
            s1 = Student(
                registration_number="24091A0801",
                name="Indep III Leader",
                gender="Male",
                date_of_birth=date(2005, 1, 10),
                password_hash=hash_secret("10/01/2005"),
                year="III Year",
                semester="III-II",
                section="A1",
                cgpa=8.5,
            )
            s2 = Student(
                registration_number="24091A0802",
                name="Indep III Member",
                gender="Female",
                date_of_birth=date(2005, 2, 11),
                password_hash=hash_secret("11/02/2005"),
                year="III Year",
                semester="III-II",
                section="A1",
                cgpa=8.6,
            )
            db.add_all([s1, s2])
            db.flush()

            t_iii = Team(
                team_number="24CSE120",
                group_name="Group A",
                team_size=2,
                leader_student_id=s1.id,
                is_locked=True,
            )
            db.add(t_iii)
            db.flush()
            db.add_all(
                [
                    TeamMember(
                        team_id=t_iii.id,
                        student_id=s1.id,
                        member_order=1,
                        is_leader=True,
                        student_name=s1.name,
                        registration_number=s1.registration_number,
                        gender=s1.gender,
                        mobile_number="9876546001",
                        email="ind1@rgmcet.edu.in",
                        cgpa=8.5,
                        section="A1",
                        group_name="Group A",
                        github_url="https://github.com/ind1",
                        linkedin_url="https://linkedin.com/in/ind1",
                    ),
                    TeamMember(
                        team_id=t_iii.id,
                        student_id=s2.id,
                        member_order=2,
                        is_leader=False,
                        student_name=s2.name,
                        registration_number=s2.registration_number,
                        gender=s2.gender,
                        mobile_number="9876546002",
                        email="ind2@rgmcet.edu.in",
                        cgpa=8.6,
                        section="A1",
                        group_name="Group A",
                        github_url="https://github.com/ind2",
                        linkedin_url="https://linkedin.com/in/ind2",
                    ),
                ]
            )
            db.commit()
            fac_id = fac.id
            t_iii_id = t_iii.id

        def override_get_db():
            db = TestingSessionLocal()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        try:
            with TestClient(app) as client:
                tok = client.post(
                    "/api/auth/student/login",
                    json={"registration_number": "24091A0801", "password": "10/01/2005"},
                ).json()["access_token"]
                assert (
                    client.post(
                        "/api/teams/faculty-guide",
                        headers={"Authorization": f"Bearer {tok}"},
                        json={"faculty_id": fac_id, "meeting_confirmed": True},
                    ).status_code
                    == 201
                )

                fac_hdr = {
                    "Authorization": f"Bearer {client.post('/api/auth/faculty/login', json={'username': 'indep_fac@rgmcet.edu.in', 'password': 'rgm@123'}).json()['access_token']}"
                }
                assert (
                    client.post(
                        f"/api/faculty/my-teams/{t_iii_id}/approve", headers=fac_hdr
                    ).status_code
                    == 200
                )

                dash = client.get("/api/faculty/dashboard", headers=fac_hdr).json()
                assert dash["count_validation"]["second_year"]["can_final_accept"] is False
                assert dash["count_validation"]["third_year"]["can_final_accept"] is True

                # Second Year blocked (409)
                assert (
                    client.post(
                        "/api/faculty/my-teams/final-accept?academic_year=Second%20Year",
                        headers=fac_hdr,
                    ).status_code
                    == 409
                )

                # Third Year succeeds independently even though Second Year is mismatched!
                fin_iii = client.post(
                    "/api/faculty/my-teams/final-accept?academic_year=Third%20Year",
                    headers=fac_hdr,
                )
                assert fin_iii.status_code == 200, fin_iii.text
                assert fin_iii.json()["academic_year"] == "Third Year"
                assert fin_iii.json()["final_accepted_teams_count"] == 1

                # Admin Portal shows ii_year_final_accepted=False, iii_year_final_accepted=True
                settings = get_settings()
                ad_hdr = {
                    "Authorization": f"Bearer {client.post('/api/auth/admin/login', json={'username': settings.DEFAULT_ADMIN_USERNAME, 'password': settings.DEFAULT_ADMIN_PASSWORD}).json()['access_token']}"
                }
                ad_facs = client.get("/api/admin/faculty", headers=ad_hdr).json()
                fac_row = next(f for f in ad_facs if f["id"] == fac_id)
                assert fac_row["ii_year_final_accepted"] is False
                assert fac_row["iii_year_final_accepted"] is True
        finally:
            app.dependency_overrides.clear()
    finally:
        engine.dispose()


def test_reject_provisionally_approved_team_before_and_locked_after_final_acceptance():
    engine, TestingSessionLocal = _build_sqlite_client()
    try:
        with TestingSessionLocal() as db:
            ensure_seed_data(db)
            cfg = db.query(PortalServerConfig).filter(PortalServerConfig.id == 1).first()
            cfg.faculty_selection_status = "RUNNING"

            fac = Faculty(
                faculty_code="FAC995",
                original_serial_number=1,
                name="Dr. Provisional Reject Faculty",
                designation="Professor",
                department="CSE",
                ii_year_capacity=0,
                iii_year_capacity=5,
                max_teams=10,
                is_eligible_for_selection=True,
                status="Active",
            )
            db.add(fac)
            db.flush()
            db.add(
                FacultyAccount(
                    faculty_id=fac.id,
                    faculty_name=fac.name,
                    username="prov_rej@rgmcet.edu.in",
                    password_hash=hash_secret("rgm@123"),
                    role="faculty",
                    is_active=True,
                    must_change_password=False,
                )
            )

            specs = [
                ("24091A0901", "PR T1 Leader", "Male", "10/01/2005"),
                ("24091A0902", "PR T1 Member", "Female", "11/01/2005"),
                ("24091A0903", "PR T2 Leader", "Male", "12/01/2005"),
                ("24091A0904", "PR T2 Member 2", "Female", "13/01/2005"),
                ("24091A0905", "PR T2 Member 3", "Male", "14/01/2005"),
                ("24091A0906", "PR T3 Leader", "Female", "15/01/2005"),
                ("24091A0907", "PR T3 Member", "Male", "16/01/2005"),
            ]
            students = []
            for reg, name, gender, dob in specs:
                d, m, y = [int(x) for x in dob.split("/")]
                students.append(
                    Student(
                        registration_number=reg,
                        name=name,
                        gender=gender,
                        date_of_birth=date(y, m, d),
                        password_hash=hash_secret(dob),
                        year="III Year",
                        semester="III-II",
                        section="A1",
                        cgpa=8.5,
                    )
                )
            db.add_all(students)
            db.flush()

            t1 = Team(team_number="24CSE131", group_name="Group A", team_size=2, leader_student_id=students[0].id, is_locked=True)
            t2 = Team(team_number="24CSE132", group_name="Group A", team_size=3, leader_student_id=students[2].id, is_locked=True)
            t3 = Team(team_number="24CSE133", group_name="Group A", team_size=2, leader_student_id=students[5].id, is_locked=True)
            db.add_all([t1, t2, t3])
            db.flush()

            for idx, (tid, st, order, is_ldr) in enumerate(
                [
                    (t1.id, students[0], 1, True),
                    (t1.id, students[1], 2, False),
                    (t2.id, students[2], 1, True),
                    (t2.id, students[3], 2, False),
                    (t2.id, students[4], 3, False),
                    (t3.id, students[5], 1, True),
                    (t3.id, students[6], 2, False),
                ],
                start=1,
            ):
                db.add(
                    TeamMember(
                        team_id=tid,
                        student_id=st.id,
                        member_order=order,
                        is_leader=is_ldr,
                        student_name=st.name,
                        registration_number=st.registration_number,
                        gender=st.gender,
                        mobile_number=f"987654700{idx}",
                        email=f"pr{idx}@rgmcet.edu.in",
                        cgpa=8.5,
                        section="A1",
                        group_name="Group A",
                        github_url=f"https://github.com/pr{idx}",
                        linkedin_url=f"https://linkedin.com/in/pr{idx}",
                    )
                )
            db.commit()
            fac_id = fac.id
            t1_id, t2_id, t3_id = t1.id, t2.id, t3.id

        def override_get_db():
            db = TestingSessionLocal()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        try:
            with TestClient(app) as client:
                for reg, dob in [("24091A0901", "10/01/2005"), ("24091A0903", "12/01/2005"), ("24091A0906", "15/01/2005")]:
                    tok = client.post("/api/auth/student/login", json={"registration_number": reg, "password": dob}).json()["access_token"]
                    assert (
                        client.post(
                            "/api/teams/faculty-guide",
                            headers={"Authorization": f"Bearer {tok}"},
                            json={"faculty_id": fac_id, "meeting_confirmed": True},
                        ).status_code
                        == 201
                    )

                fac_hdr = {
                    "Authorization": f"Bearer {client.post('/api/auth/faculty/login', json={'username': 'prov_rej@rgmcet.edu.in', 'password': 'rgm@123'}).json()['access_token']}"
                }
                # Provisionally approve all 3 (7 students > expected 5)
                for tid in (t1_id, t2_id, t3_id):
                    assert client.post(f"/api/faculty/my-teams/{tid}/approve", headers=fac_hdr).status_code == 200

                dash1 = client.get("/api/faculty/dashboard", headers=fac_hdr).json()
                assert dash1["count_validation"]["third_year"]["actual_student_count"] == 7
                assert dash1["count_validation"]["third_year"]["can_final_accept"] is False

                # Reject provisionally approved T3 directly -> drops approved count from 7 to 5
                rej3 = client.post(
                    f"/api/faculty/my-teams/{t3_id}/reject",
                    headers=fac_hdr,
                    json={"rejection_reason": "Exceeds allocated student count"},
                )
                assert rej3.status_code == 200, rej3.text
                assert rej3.json()["approval_status"] == "REJECTED"

                dash2 = client.get("/api/faculty/dashboard", headers=fac_hdr).json()
                assert dash2["count_validation"]["third_year"]["actual_student_count"] == 5
                assert dash2["count_validation"]["third_year"]["can_final_accept"] is True

                # Final accept Third Year -> succeeds
                fin = client.post("/api/faculty/my-teams/final-accept?academic_year=Third%20Year", headers=fac_hdr)
                assert fin.status_code == 200, fin.text

                # Direct API attempt to reject finalized T1 is blocked (409)
                locked_rej = client.post(
                    f"/api/faculty/my-teams/{t1_id}/reject",
                    headers=fac_hdr,
                    json={"rejection_reason": "Should fail after final acceptance"},
                )
                assert locked_rej.status_code == 409
        finally:
            app.dependency_overrides.clear()
    finally:
        engine.dispose()
