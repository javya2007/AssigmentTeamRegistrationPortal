import os

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.config import get_settings
from app.database import Base, get_db
from app.main import app
from app.seed import ensure_seed_data

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL")


@pytest.fixture(scope="module")
def db_engine():
    if not TEST_DB_URL:
        pytest.skip("TEST_DATABASE_URL must be set to run PostgreSQL integration tests.")
    engine = create_engine(TEST_DB_URL, future=True)
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture()
def client(db_engine):
    TestingSessionLocal = sessionmaker(
        bind=db_engine, autocommit=False, autoflush=False, expire_on_commit=False
    )
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE TABLE faculty, faculty_audit_logs, allocation_history, "
                "faculty_team_allocations, faculty_subject_allocations, faculties, "
                "terms_acceptance, team_members, teams, team_counters, students, admins "
                "RESTART IDENTITY CASCADE"
            )
        )
    with TestingSessionLocal() as db:
        ensure_seed_data(db)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _admin_login(client: TestClient) -> str:
    settings = get_settings()
    resp = client.post(
        "/api/auth/admin/login",
        json={
            "username": settings.DEFAULT_ADMIN_USERNAME,
            "password": settings.DEFAULT_ADMIN_PASSWORD,
        },
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def test_faculty_portal_auth_and_rbac_workflow(client: TestClient):
    admin_token = _admin_login(client)
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    # 1 & 2. Create faculty account for Sravankumar Reddy -> sravankumarreddy@rgmcet.edu.in
    create_resp = client.post(
        "/api/admin/faculty/accounts",
        headers=admin_headers,
        json={"faculty_name": "Sravankumar Reddy"},
    )
    assert create_resp.status_code == 201, create_resp.text
    acc = create_resp.json()
    assert acc["username"] == "sravankumarreddy@rgmcet.edu.in"
    assert acc["must_change_password"] is True
    assert acc["is_active"] is True
    assert "password" not in acc and "password_hash" not in acc

    # 9. Duplicate username handling -> sravankumarreddy2@rgmcet.edu.in
    dup_resp = client.post(
        "/api/admin/faculty/accounts",
        headers=admin_headers,
        json={"faculty_name": "Sravankumar Reddy"},
    )
    assert dup_resp.status_code == 201, dup_resp.text
    assert dup_resp.json()["username"] == "sravankumarreddy2@rgmcet.edu.in"

    # 6. Incorrect password is rejected
    bad_login = client.post(
        "/api/faculty/login",
        json={"username": "sravankumarreddy@rgmcet.edu.in", "password": "wrong-password"},
    )
    assert bad_login.status_code == 401

    # 3. Log in using initial password rgm@123 (including uppercase username normalization)
    login_resp = client.post(
        "/api/faculty/login",
        json={"username": "  SRAVANKUMARREDDY@RGMCET.EDU.IN  ", "password": "rgm@123"},
    )
    assert login_resp.status_code == 200, login_resp.text
    login_data = login_resp.json()
    fac_token = login_data["access_token"]
    fac_headers = {"Authorization": f"Bearer {fac_token}"}
    assert login_data["user"]["role"] == "faculty"
    assert login_data["user"]["must_change_password"] is True

    # 4. Require password change on first login before accessing dashboard
    blocked_dash = client.get("/api/faculty/dashboard", headers=fac_headers)
    assert blocked_dash.status_code == 403

    change_resp = client.post(
        "/api/auth/faculty/change-password",
        headers=fac_headers,
        json={
            "current_password": "rgm@123",
            "new_password": "Faculty@Secure2026",
            "confirm_password": "Faculty@Secure2026",
        },
    )
    assert change_resp.status_code == 200, change_resp.text
    assert change_resp.json()["must_change_password"] is False

    # 5. New password works & dashboard is now accessible
    relogin = client.post(
        "/api/faculty/login",
        json={
            "username": "sravankumarreddy@rgmcet.edu.in",
            "password": "Faculty@Secure2026",
        },
    )
    assert relogin.status_code == 200
    new_headers = {"Authorization": f"Bearer {relogin.json()['access_token']}"}
    dash_resp = client.get("/api/faculty/dashboard", headers=new_headers)
    assert dash_resp.status_code == 200
    assert dash_resp.json()["account"]["username"] == "sravankumarreddy@rgmcet.edu.in"

    # 8. Faculty cannot access admin or student-only routes
    assert client.get("/api/admin/stats", headers=new_headers).status_code == 403
    assert client.get("/api/student/me", headers=new_headers).status_code == 403

    # 7. Inactive faculty cannot log in
    deact = client.patch(
        f"/api/admin/faculty/accounts/{acc['id']}/status?is_active=false",
        headers=admin_headers,
    )
    assert deact.status_code == 200
    inactive_login = client.post(
        "/api/faculty/login",
        json={
            "username": "sravankumarreddy@rgmcet.edu.in",
            "password": "Faculty@Secure2026",
        },
    )
    assert inactive_login.status_code == 401
