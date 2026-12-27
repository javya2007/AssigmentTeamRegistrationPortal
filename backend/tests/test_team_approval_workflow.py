import os
from datetime import date

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import get_settings
from app.database import Base, get_db
from app.main import app
from app.models import (
    Faculty,
    FacultyAccount,
    Student,
)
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


def _seed_students_and_faculty(SessionLocal):
    with SessionLocal() as db:
        students = [
            Student(
                registration_number="24091A0501",
                name="Alice Leader",
                gender="Female",
                date_of_birth=date(2005, 5, 10),
                password_hash=hash_secret("10/05/2005"),
                section="A1",
                group_name="A",
                academic_year="II-II",
                cgpa="8.50",
            ),
            Student(
                registration_number="24091A0502",
                name="Bob Member",
                gender="Male",
                date_of_birth=date(2005, 6, 12),
                password_hash=hash_secret("12/06/2005"),
                section="A1",
                group_name="A",
                academic_year="II-II",
                cgpa="8.10",
            ),
            Student(
                registration_number="24091A0503",
                name="Carol Second",
                gender="Female",
                date_of_birth=date(2005, 7, 15),
                password_hash=hash_secret("15/07/2005"),
                section="A1",
                group_name="A",
                academic_year="II-II",
                cgpa="8.40",
            ),
            Student(
                registration_number="24091A0504",
                name="Dave Second",
                gender="Male",
                date_of_birth=date(2005, 8, 20),
                password_hash=hash_secret("20/08/2005"),
                section="A1",
                group_name="A",
                academic_year="II-II",
                cgpa="8.20",
            ),
        ]
        db.add_all(students)

        fac1 = Faculty(
            faculty_code="FAC001",
            original_serial_number=1,
            name="Dr. Faculty One",
            designation="Professor",
            department="CSE",
            status="Active",
            max_teams=10,
            ii_year_capacity=20,
            iii_year_capacity=20,
            is_eligible_for_selection=True,
        )
        fac2 = Faculty(
            faculty_code="FAC002",
            original_serial_number=2,
            name="Dr. Faculty Two",
            designation="Associate Professor",
            department="CSE",
            status="Active",
            max_teams=10,
            ii_year_capacity=20,
            iii_year_capacity=20,
            is_eligible_for_selection=True,
        )
        db.add_all([fac1, fac2])
        db.flush()

        acc1 = FacultyAccount(
            faculty_id=fac1.id,
            faculty_name="Dr. Faculty One",
            username="facultyone@rgmcet.edu.in",
            password_hash=hash_secret("Pass@1234"),
            role="faculty",
            is_active=True,
            must_change_password=False,
        )
        acc2 = FacultyAccount(
            faculty_id=fac2.id,
            faculty_name="Dr. Faculty Two",
            username="facultytwo@rgmcet.edu.in",
            password_hash=hash_secret("Pass@1234"),
            role="faculty",
            is_active=True,
            must_change_password=False,
        )
        db.add_all([acc1, acc2])
        db.commit()
        return fac1.id, fac2.id


def _student_login(client: TestClient, reg_no: str, dob_str: str) -> dict[str, str]:
    resp = client.post(
        "/api/auth/student/login",
        json={"registration_number": reg_no, "password": dob_str},
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _faculty_login(client: TestClient, username: str, password: str) -> dict[str, str]:
    resp = client.post(
        "/api/auth/faculty/login",
        json={"username": username, "password": password},
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _submit_team(client: TestClient, headers: dict[str, str], members: list[dict], faculty_id: int | None):
    payload = {
        "team_size": len(members),
        "leader_registration_number": members[0]["registration_number"],
        "faculty_id": faculty_id,
        "terms_accepted": True,
        "members": members,
    }
    return client.post("/api/teams/submit", headers=headers, json=payload)


def test_team_approval_workflow_end_to_end(client_and_session, monkeypatch):
    client, SessionLocal = client_and_session
    fac1_id, fac2_id = _seed_students_and_faculty(SessionLocal)

    dispatched_calls = []

    def fake_dispatch(*args, **kwargs):
        dispatched_calls.append((args, kwargs))

    monkeypatch.setattr(
        "app.services.email_service.dispatch_team_approval_emails_background",
        fake_dispatch,
    )

    s1_headers = _student_login(client, "24091A0501", "10/05/2005")
    s2_headers = _student_login(client, "24091A0502", "12/06/2005")
    s3_headers = _student_login(client, "24091A0503", "15/07/2005")
    f1_headers = _faculty_login(client, "facultyone@rgmcet.edu.in", "Pass@1234")
    f2_headers = _faculty_login(client, "facultytwo@rgmcet.edu.in", "Pass@1234")
    admin_headers = _admin_headers(client)

    # 1. Submit Team 1 to Faculty 1
    r1 = _submit_team(
        client,
        s1_headers,
        [
            {
                "registration_number": "24091A0501",
                "mobile_number": "9876543210",
                "email": "alice@example.com",
                "github_url": "https://github.com/alice0501",
                "linkedin_url": "https://linkedin.com/in/alice0501",
            },
            {
                "registration_number": "24091A0502",
                "mobile_number": "9876543211",
                "email": "bob@example.com",
                "github_url": "https://github.com/bob0502",
                "linkedin_url": "https://linkedin.com/in/bob0502",
            },
        ],
        fac1_id,
    )
    assert r1.status_code == 201, r1.text
    team1 = r1.json()
    assert team1["approval_status"] == "PENDING"
    assert team1["allocated_faculty_id"] == fac1_id

    # 2. Submit Team 2 to Faculty 2
    r2 = _submit_team(
        client,
        s3_headers,
        [
            {
                "registration_number": "24091A0503",
                "mobile_number": "9876543212",
                "email": "carol@example.com",
                "github_url": "https://github.com/carol0503",
                "linkedin_url": "https://linkedin.com/in/carol0503",
            },
            {
                "registration_number": "24091A0504",
                "mobile_number": "9876543213",
                "email": "dave@example.com",
                "github_url": "https://github.com/dave0504",
                "linkedin_url": "https://linkedin.com/in/dave0504",
            },
        ],
        fac2_id,
    )
    assert r2.status_code == 201, r2.text
    team2 = r2.json()
    assert team2["approval_status"] == "PENDING"

    # 3. Faculty 1 sees only Team 1 (both /dashboard and /my-teams); Faculty 2 does not see Team 1
    dash_1 = client.get("/api/faculty/dashboard", headers=f1_headers)
    assert dash_1.status_code == 200, dash_1.text
    assert [t["team_id"] for t in dash_1.json()["allocated_teams"]] == [team1["id"]]

    my_teams_1 = client.get("/api/faculty/my-teams", headers=f1_headers)
    assert my_teams_1.status_code == 200, my_teams_1.text
    assert [t["team_id"] for t in my_teams_1.json()] == [team1["id"]]

    my_teams_2 = client.get("/api/faculty/my-teams", headers=f2_headers)
    assert my_teams_2.status_code == 200, my_teams_2.text
    assert [t["team_id"] for t in my_teams_2.json()] == [team2["id"]]

    # 4. Faculty 2 cannot approve Faculty 1's team -> 403
    forbidden_approve = client.post(
        f"/api/faculty/my-teams/{team1['id']}/approve", headers=f2_headers
    )
    assert forbidden_approve.status_code == 403

    # 5. Student cannot call faculty approve -> 403
    student_approve = client.post(
        f"/api/faculty/my-teams/{team1['id']}/approve", headers=s1_headers
    )
    assert student_approve.status_code == 403

    # 6. Nonexistent team -> 404
    not_found = client.post("/api/faculty/my-teams/999999/approve", headers=f1_headers)
    assert not_found.status_code == 404

    # 7. Faculty 1 approves Team 1
    approve_resp = client.post(
        f"/api/faculty/my-teams/{team1['id']}/approve", headers=f1_headers
    )
    assert approve_resp.status_code == 200, approve_resp.text
    approve_data = approve_resp.json()
    assert approve_data["approval_status"] == "APPROVED"
    assert approve_data["approved_at"] is not None
    assert len(dispatched_calls) == 1
    assert dispatched_calls[0][0][2] == "APPROVED"
    assert dispatched_calls[0][0][0] == team1["id"]

    # 8. Duplicate approve/reject on Team 1 -> 409
    dup_approve = client.post(
        f"/api/faculty/my-teams/{team1['id']}/approve", headers=f1_headers
    )
    assert dup_approve.status_code == 409
    dup_reject = client.post(
        f"/api/faculty/my-teams/{team1['id']}/reject",
        headers=f1_headers,
        json={"rejection_reason": "Too late to reject"},
    )
    assert dup_reject.status_code == 409

    # 9. Rejecting Team 2 with empty/short reason -> 422
    bad_reject = client.post(
        f"/api/faculty/my-teams/{team2['id']}/reject",
        headers=f2_headers,
        json={"rejection_reason": "no"},
    )
    assert bad_reject.status_code == 422

    # 10. Faculty 2 rejects Team 2 with valid reason
    reject_resp = client.post(
        f"/api/faculty/my-teams/{team2['id']}/reject",
        headers=f2_headers,
        json={"rejection_reason": "Please include a valid IEEE base paper topic."},
    )
    assert reject_resp.status_code == 200, reject_resp.text
    reject_data = reject_resp.json()
    assert reject_data["approval_status"] == "REJECTED"
    assert reject_data["rejection_reason"] == "Please include a valid IEEE base paper topic."
    assert len(dispatched_calls) == 2
    assert dispatched_calls[1][0][2] == "REJECTED"

    # 11. Student status endpoints reflect APPROVED for ALL members and REJECTED with reason
    st1 = client.get("/api/student/my-team/status", headers=s1_headers)
    assert st1.status_code == 200, st1.text
    assert st1.json()["registered"] is True
    assert st1.json()["team"]["approval_status"] == "APPROVED"
    assert st1.json()["team"]["allocated_faculty_name"] == "Dr. Faculty One"

    st1_member = client.get("/api/student/my-team/status", headers=s2_headers)
    assert st1_member.status_code == 200, st1_member.text
    assert st1_member.json()["team"]["approval_status"] == "APPROVED"

    # Admin teams endpoint includes allocated_faculty_email
    admin_teams = client.get("/api/admin/teams", headers=admin_headers)
    assert admin_teams.status_code == 200, admin_teams.text
    raw_teams = admin_teams.json()
    team_items = raw_teams if isinstance(raw_teams, list) else raw_teams["items"]
    assert any(
        t["id"] == team1["id"] and t["allocated_faculty_email"] == "facultyone@rgmcet.edu.in"
        for t in team_items
    )

    st2 = client.get("/api/student/my-team/status", headers=s3_headers)
    assert st2.status_code == 200, st2.text
    assert st2.json()["registered"] is True
    assert st2.json()["team"]["approval_status"] == "REJECTED"
    assert (
        st2.json()["team"]["rejection_reason"]
        == "Please include a valid IEEE base paper topic."
    )

    # 12. Admin approval monitoring endpoint
    admin_approvals = client.get("/api/admin/team-approvals", headers=admin_headers)
    assert admin_approvals.status_code == 200, admin_approvals.text
    body = admin_approvals.json()
    assert body["total_teams"] == 2
    assert body["approved_count"] == 1
    assert body["rejected_count"] == 1
    assert body["pending_count"] == 0

    filtered_rejected = client.get(
        "/api/admin/team-approvals?approval_status=REJECTED", headers=admin_headers
    )
    assert filtered_rejected.status_code == 200
    assert len(filtered_rejected.json()["teams"]) == 1
    assert filtered_rejected.json()["teams"][0]["team_number"] == team2["team_number"]
