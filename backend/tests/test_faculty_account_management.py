from datetime import date
import os

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import get_settings
from app.database import Base, get_db
from app.main import app
from app.models import Faculty, FacultyTeamAllocation, Student, Team, TeamMember
from app.rate_limit import _memory_buckets
from app.seed import ensure_seed_data
from app.security import hash_secret

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL")


@pytest.fixture(scope="module")
def db_engine():
    if TEST_DB_URL:
        engine = create_engine(TEST_DB_URL, future=True)
    else:
        engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
            future=True,
        )
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture()
def client_and_session(db_engine):
    TestingSessionLocal = sessionmaker(
        bind=db_engine, autocommit=False, autoflush=False, expire_on_commit=False
    )
    with db_engine.begin() as conn:
        if db_engine.dialect.name == "postgresql":
            conn.execute(
                text(
                    "TRUNCATE TABLE faculty, faculty_audit_logs, allocation_history, "
                    "faculty_team_allocations, faculty_subject_allocations, faculties, "
                    "terms_acceptance, team_members, teams, team_counters, students, admins "
                    "RESTART IDENTITY CASCADE"
                )
            )
        else:
            for tbl in (
                "faculty",
                "faculty_audit_logs",
                "allocation_history",
                "faculty_team_allocations",
                "faculty_subject_allocations",
                "faculties",
                "terms_acceptance",
                "team_members",
                "teams",
                "team_counters",
                "students",
                "admins",
            ):
                conn.execute(text(f"DELETE FROM {tbl}"))
    with TestingSessionLocal() as db:
        ensure_seed_data(db)
    _memory_buckets.clear()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client, TestingSessionLocal
    app.dependency_overrides.clear()


def _admin_headers(client: TestClient) -> dict[str, str]:
    settings = get_settings()
    resp = client.post(
        "/api/auth/admin/login",
        json={
            "username": settings.DEFAULT_ADMIN_USERNAME,
            "password": settings.DEFAULT_ADMIN_PASSWORD,
        },
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _seed_faculty_and_team(SessionLocal):
    with SessionLocal() as db:
        fac1 = Faculty(
            faculty_code="FAC101",
            original_serial_number=1,
            name="Dr. Sravankumar Reddy",
            designation="Professor",
            department="CSE",
            status="Active",
            max_teams=5,
        )
        fac2 = Faculty(
            faculty_code="FAC102",
            original_serial_number=2,
            name="Ms. Anitha Rao",
            designation="Assistant Professor",
            department="CSE",
            status="Active",
            max_teams=5,
        )
        db.add_all([fac1, fac2])
        db.flush()

        s1 = Student(
            registration_number="24091A0510",
            name="Student Ten",
            gender="Male",
            date_of_birth=date(2005, 5, 10),
            password_hash=hash_secret("10/05/2005"),
            section="A1",
            group_name="A",
            academic_year="II-II",
        )
        s2 = Student(
            registration_number="24091A0511",
            name="Student Eleven",
            gender="Female",
            date_of_birth=date(2005, 6, 11),
            password_hash=hash_secret("11/06/2005"),
            section="A1",
            group_name="A",
            academic_year="II-II",
        )
        db.add_all([s1, s2])
        db.flush()

        team = Team(
            team_number="24CSE010",
            group_name="Group A",
            team_size=2,
            leader_student_id=s1.id,
            approval_status="PENDING",
        )
        db.add(team)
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
                    email="ten@example.com",
                    section="A1",
                    group_name="Group A",
                    github_url="https://github.com/ten0510",
                    linkedin_url="https://linkedin.com/in/ten0510",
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
                    email="eleven@example.com",
                    section="A1",
                    group_name="Group A",
                    github_url="https://github.com/eleven0511",
                    linkedin_url="https://linkedin.com/in/eleven0511",
                ),
            ]
        )
        db.add(FacultyTeamAllocation(team_id=team.id, faculty_id=fac1.id, allocated_by="ADMIN"))
        db.commit()
        return fac1.id, fac2.id, team.id


def test_faculty_account_creation_email_edit_and_optional_password_change(
    client_and_session,
):
    client, SessionLocal = client_and_session
    fac1_id, fac2_id, team_id = _seed_faculty_and_team(SessionLocal)
    admin_headers = _admin_headers(client)

    # 1 & 2. Admin creates faculty account with default initial password rgm@123
    c1 = client.post(
        "/api/admin/faculty/accounts",
        headers=admin_headers,
        json={"faculty_id": fac1_id, "email": "sravan@rgmcet.edu.in"},
    )
    assert c1.status_code == 201, c1.text
    acc1 = c1.json()
    assert acc1["username"] == "sravan@rgmcet.edu.in"
    assert acc1["faculty_id"] == fac1_id
    assert "password_hash" not in acc1 and "password" not in acc1

    # 3. Faculty logs in with email and default initial password rgm@123
    login1 = client.post(
        "/api/auth/faculty/login",
        json={"username": "sravan@rgmcet.edu.in", "password": "rgm@123"},
    )
    assert login1.status_code == 200, login1.text
    f1_headers = {"Authorization": f"Bearer {login1.json()['access_token']}"}

    # Optional password change: faculty can already access dashboard & my-teams without changing password
    dash = client.get("/api/faculty/dashboard", headers=f1_headers)
    assert dash.status_code == 200, dash.text
    assert [t["team_id"] for t in dash.json()["allocated_teams"]] == [team_id]

    # 14. Non-admin cannot access admin account management APIs
    assert client.get("/api/admin/faculty/accounts", headers=f1_headers).status_code == 403
    assert (
        client.post(
            "/api/admin/faculty/accounts",
            headers=f1_headers,
            json={"faculty_id": fac2_id},
        ).status_code
        == 403
    )

    # 4. Duplicate faculty email is rejected
    dup_create = client.post(
        "/api/admin/faculty/accounts",
        headers=admin_headers,
        json={"faculty_id": fac2_id, "email": "sravan@rgmcet.edu.in"},
    )
    assert dup_create.status_code == 409

    # Create second faculty account
    c2 = client.post(
        "/api/admin/faculty/accounts",
        headers=admin_headers,
        json={"faculty_id": fac2_id, "email": "anitha@rgmcet.edu.in"},
    )
    assert c2.status_code == 201, c2.text
    acc2 = c2.json()

    # 5. Admin edits faculty email
    edit_dup = client.put(
        f"/api/admin/faculty/accounts/{acc1['id']}/email",
        headers=admin_headers,
        json={"email": "anitha@rgmcet.edu.in"},
    )
    assert edit_dup.status_code == 409

    edit_ok = client.put(
        f"/api/admin/faculty/accounts/{acc1['id']}/email",
        headers=admin_headers,
        json={"email": "sravan.reddy@rgmcet.edu.in"},
    )
    assert edit_ok.status_code == 200, edit_ok.text
    assert edit_ok.json()["username"] == "sravan.reddy@rgmcet.edu.in"
    assert edit_ok.json()["faculty_id"] == fac1_id

    # 6 & 7. Faculty logs in with updated email and retains faculty_id & team assignment
    login_updated = client.post(
        "/api/auth/faculty/login",
        json={"username": "sravan.reddy@rgmcet.edu.in", "password": "rgm@123"},
    )
    assert login_updated.status_code == 200, login_updated.text
    f1_new_headers = {"Authorization": f"Bearer {login_updated.json()['access_token']}"}
    my_teams = client.get("/api/faculty/my-teams", headers=f1_new_headers)
    assert my_teams.status_code == 200
    assert [t["team_id"] for t in my_teams.json()] == [team_id]

    # 8. Faculty views own profile (no password_hash exposed)
    prof = client.get("/api/faculty/profile", headers=f1_new_headers)
    assert prof.status_code == 200, prof.text
    assert prof.json()["username"] == "sravan.reddy@rgmcet.edu.in"
    assert "password_hash" not in prof.json()

    # 10, 11, 12. Validation errors on change password
    wrong_cur = client.post(
        "/api/faculty/change-password",
        headers=f1_new_headers,
        json={
            "current_password": "wrongpassword",
            "new_password": "NewStrong@123",
            "confirm_password": "NewStrong@123",
        },
    )
    assert wrong_cur.status_code == 401

    mismatch = client.post(
        "/api/faculty/change-password",
        headers=f1_new_headers,
        json={
            "current_password": "rgm@123",
            "new_password": "NewStrong@123",
            "confirm_password": "OtherStrong@123",
        },
    )
    assert mismatch.status_code == 422

    empty_pw = client.post(
        "/api/faculty/change-password",
        headers=f1_new_headers,
        json={
            "current_password": "rgm@123",
            "new_password": "",
            "confirm_password": "",
        },
    )
    assert empty_pw.status_code == 422

    # 9. Successful password change
    ok_pw = client.post(
        "/api/faculty/change-password",
        headers=f1_new_headers,
        json={
            "current_password": "rgm@123",
            "new_password": "NewStrong@123",
            "confirm_password": "NewStrong@123",
        },
    )
    assert ok_pw.status_code == 200, ok_pw.text
    assert ok_pw.json()["must_change_password"] is False

    # Login with new password works; old password rejected
    assert (
        client.post(
            "/api/auth/faculty/login",
            json={"username": "sravan.reddy@rgmcet.edu.in", "password": "rgm@123"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/auth/faculty/login",
            json={"username": "sravan.reddy@rgmcet.edu.in", "password": "NewStrong@123"},
        ).status_code
        == 200
    )

    # 13 & 16. Faculty 2 still works with their own account and cannot alter Faculty 1's password
    login2 = client.post(
        "/api/auth/faculty/login",
        json={"username": "anitha@rgmcet.edu.in", "password": "rgm@123"},
    )
    assert login2.status_code == 200
    f2_headers = {"Authorization": f"Bearer {login2.json()['access_token']}"}
    assert (
        client.put(
            f"/api/admin/faculty/accounts/{acc1['id']}/password",
            headers=f2_headers,
            json={"new_password": "Hacked@123"},
        ).status_code
        == 403
    )

    # 15. List accounts never exposes password_hash
    listed = client.get("/api/admin/faculty/accounts", headers=admin_headers)
    assert listed.status_code == 200
    for item in listed.json():
        assert "password_hash" not in item and "password" not in item
    assert {acc1["id"], acc2["id"]}.issubset({item["id"] for item in listed.json()})
