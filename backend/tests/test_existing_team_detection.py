from io import BytesIO
import os

from fastapi.testclient import TestClient
from openpyxl import Workbook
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
                "TRUNCATE TABLE student_import_logs, terms_acceptance, team_members, teams, team_counters, students, admins "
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


def _build_team_xlsx_with_blank_rows() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.append([
        "Team Number",
        "Student Name",
        "Registration Number",
        "Mobile Number",
        "Email ID",
        "Gender",
        "CGPA",
        "Section",
        "GitHub Link",
        "LinkedIn Link",
    ])
    ws.append([
        "24CSE001",
        "Aarav Sharma (Leader)",
        "24091A0501",
        "9876543210",
        "aarav@rgmcet.edu.in",
        "Male",
        "8.50",
        "A1",
        "https://github.com/aaravsharma",
        "https://www.linkedin.com/in/aaravsharma",
    ])
    # Blank Team Number cell -> carries forward 24CSE001
    ws.append([
        "",
        "Diya Reddy",
        "24091A0502",
        "9876543211",
        "diya@rgmcet.edu.in",
        "Female",
        "8.75",
        "A2",
        "https://github.com/diyareddy",
        "https://www.linkedin.com/in/diyareddy",
    ])
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_existing_team_detection_and_duplicate_prevention(client: TestClient):
    headers = _admin_headers(client)

    csv_data = (
        "registration_number,name,date_of_birth,gender,section\n"
        "24091A0501,Aarav Sharma,15-08-2006,Male,A1\n"
        "24091A0502,Diya Reddy,22-03-2006,Female,A2\n"
        "24091A0503,Rohan Verma,10-11-2005,Male,A3\n"
        "24091A0504,Ananya Iyer,05-01-2006,Female,A1\n"
    ).encode("utf-8")
    up_stu = client.post(
        "/api/admin/students/upload",
        headers=headers,
        files={"file": ("students.csv", csv_data, "text/csv")},
    )
    assert up_stu.status_code == 200, up_stu.text

    # Import Complete Team Details with blank Team Number carry-forward
    xlsx_bytes = _build_team_xlsx_with_blank_rows()
    imp_resp = client.post(
        "/api/admin/teams/import?dry_run=false",
        headers=headers,
        files={
            "file": (
                "Complete_Team_Details.xlsx",
                xlsx_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert imp_resp.status_code == 200, imp_resp.text
    imp_data = imp_resp.json()
    assert imp_data["imported_teams_count"] == 1
    assert imp_data["imported_members_count"] == 2

    # 1, 5, 6, 7, 9: Both leader and non-leader member see 24CSE001 (even with spaces/lowercase on login)
    for reg, dob in [("  24091a0501 ", "15/08/2006"), ("24091A0502", "22-03-2006")]:
        login = client.post(
            "/api/auth/student/login",
            json={"registration_number": reg, "password": dob},
        )
        assert login.status_code == 200, login.text
        assert login.json()["user"]["has_submitted_team"] is True
        s_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        my_team = client.get("/api/student/my-team", headers=s_headers)
        assert my_team.status_code == 200
        body = my_team.json()
        assert body["registered"] is True
        assert body["team"]["team_number"] == "24CSE001"
        assert len(body["team"]["members"]) == 2

        # Logout & re-login still shows the same existing team
        assert client.post("/api/auth/logout", headers=s_headers).status_code == 200
        relogin = client.post(
            "/api/auth/student/login",
            json={"registration_number": reg.strip().upper(), "password": dob},
        )
        assert relogin.status_code == 200
        assert relogin.json()["user"]["has_submitted_team"] is True

    # 2, 3, 8, 10: Existing team member cannot create another team or join another team
    m2_login = client.post(
        "/api/auth/student/login",
        json={"registration_number": "24091A0502", "password": "22/03/2006"},
    )
    m2_headers = {"Authorization": f"Bearer {m2_login.json()['access_token']}"}
    dup_submit = client.post(
        "/api/teams/submit",
        headers=m2_headers,
        json={
            "team_size": 2,
            "terms_accepted": True,
            "members": [
                {
                    "registration_number": "24091A0502",
                    "mobile_number": "9876543211",
                    "email": "diya@rgmcet.edu.in",
                    "github_url": "https://github.com/diyareddy",
                    "linkedin_url": "https://www.linkedin.com/in/diyareddy",
                },
                {
                    "registration_number": "24091A0503",
                    "mobile_number": "9876543212",
                    "email": "rohan@rgmcet.edu.in",
                    "github_url": "https://github.com/rohanverma",
                    "linkedin_url": "https://www.linkedin.com/in/rohanverma",
                },
            ],
        },
    )
    assert dup_submit.status_code == 409

    # 4: Student not in Complete_Team_Details can log in and register normally
    s3_login = client.post(
        "/api/auth/student/login",
        json={"registration_number": "24091A0503", "password": "10/11/2005"},
    )
    assert s3_login.status_code == 200
    assert s3_login.json()["user"]["has_submitted_team"] is False
    s3_headers = {"Authorization": f"Bearer {s3_login.json()['access_token']}"}
    assert client.get("/api/student/my-team", headers=s3_headers).json()["registered"] is False

    # Existing member cannot be added to s3's new team
    verify_taken = client.post(
        "/api/teams/verify-member",
        headers=s3_headers,
        json={"registration_number": "24091A0501"},
    )
    assert verify_taken.status_code == 200
    assert verify_taken.json()["valid"] is False
    assert verify_taken.json()["already_registered"] is True
