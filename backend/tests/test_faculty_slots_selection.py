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


def _build_slots_xlsx() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.append(["Assignment Slots for the Faculty Members"])
    ws.append(["S.No.", "Faculty Name", "Designation", "Student count for Faculty", ""])
    ws.append(["", "", "", "II Year", "III Year"])
    ws.append([1, "Dr. Eligible One", "Professor", 4, 5])
    ws.append([2, "Dr. No Slots Faculty", "Prof. & CE", "No Slots", ""])
    ws.append([3, "Ms. Assisting Faculty", "Asst. Prof", "No Slots Assist to Dr. Eligible One", ""])
    ws.append(["Total Strength", "", "", 4, 5])
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_year_wise_faculty_slots_and_capacity_enforcement(client: TestClient):
    admin_headers = _admin_headers(client)
    slots_bytes = _build_slots_xlsx()

    # 12. Idempotent re-import does not duplicate faculty
    for expected_new, expected_unchanged in [(3, 0), (0, 3)]:
        imp = client.post(
            "/api/admin/faculty/import-slots-excel",
            headers=admin_headers,
            files={
                "file": (
                    "slots.xlsx",
                    slots_bytes,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert imp.status_code == 200, imp.text
        body = imp.json()
        assert body["eligible_count"] == 1
        assert body["no_slots_count"] == 2
        assert body["imported_count"] == expected_new
        assert body["unchanged_count"] == expected_unchanged

    # Upload II Year and III Year students
    csv_students = (
        "registration_number,name,date_of_birth,gender,section,year\n"
        "25091A0501,Student TwoA,15-08-2007,Male,A1,II Year\n"
        "25091A0502,Student TwoB,16-08-2007,Female,A1,II Year\n"
        "25091A0503,Student TwoC,17-08-2007,Male,A2,II Year\n"
        "25091A0504,Student TwoD,18-08-2007,Female,A2,II Year\n"
        "25091A0505,Student TwoE,19-08-2007,Male,A3,II Year\n"
        "24091A0501,Student ThreeA,15-08-2006,Male,A1,III Year\n"
        "24091A0502,Student ThreeB,16-08-2006,Female,A1,III Year\n"
        "24091A0503,Student ThreeC,17-08-2006,Male,A1,III Year\n"
    ).encode("utf-8")
    up = client.post(
        "/api/admin/students/upload",
        headers=admin_headers,
        files={"file": ("students.csv", csv_students, "text/csv")},
    )
    assert up.status_code == 200, up.text

    # Register a 3-member II Year team
    s2_login = client.post(
        "/api/auth/student/login",
        json={"registration_number": "25091A0501", "password": "15/08/2007"},
    )
    s2_headers = {"Authorization": f"Bearer {s2_login.json()['access_token']}"}
    t2_resp = client.post(
        "/api/teams/submit",
        headers=s2_headers,
        json={
            "team_size": 3,
            "terms_accepted": True,
            "members": [
                {
                    "registration_number": "25091A0501",
                    "mobile_number": "9876543210",
                    "email": "t2a@rgmcet.edu.in",
                    "github_url": "https://github.com/t2a",
                    "linkedin_url": "https://www.linkedin.com/in/t2a",
                },
                {
                    "registration_number": "25091A0502",
                    "mobile_number": "9876543211",
                    "email": "t2b@rgmcet.edu.in",
                    "github_url": "https://github.com/t2b",
                    "linkedin_url": "https://www.linkedin.com/in/t2b",
                },
                {
                    "registration_number": "25091A0503",
                    "mobile_number": "9876543212",
                    "email": "t2c@rgmcet.edu.in",
                    "github_url": "https://github.com/t2c",
                    "linkedin_url": "https://www.linkedin.com/in/t2c",
                },
            ],
        },
    )
    assert t2_resp.status_code == 201, t2_resp.text

    # 1, 2, 3: II Year sees only Dr. Eligible One with II Year capacity = 4 (No Slots excluded)
    guide_status = client.get("/api/teams/faculty-guide", headers=s2_headers).json()
    assert guide_status["academic_year"] == "II Year"
    assert len(guide_status["faculties"]) == 1
    fac_opt = guide_status["faculties"][0]
    assert fac_opt["name"] == "Dr. Eligible One"
    assert fac_opt["total_capacity"] == 4
    assert fac_opt["remaining_slots"] == 4

    # 5, 6, 11: Select faculty -> locked for all team members
    sel = client.post(
        "/api/teams/faculty-guide",
        headers=s2_headers,
        json={"faculty_id": fac_opt["id"]},
    )
    assert sel.status_code == 201, sel.text
    assert client.post(
        "/api/teams/faculty-guide",
        headers=s2_headers,
        json={"faculty_id": fac_opt["id"]},
    ).status_code == 409

    # Another II Year 2-member team cannot exceed remaining II Year capacity (1 left < 2 needed)
    s2d_login = client.post(
        "/api/auth/student/login",
        json={"registration_number": "25091A0504", "password": "18/08/2007"},
    )
    s2d_headers = {"Authorization": f"Bearer {s2d_login.json()['access_token']}"}
    t2b_resp = client.post(
        "/api/teams/submit",
        headers=s2d_headers,
        json={
            "team_size": 2,
            "terms_accepted": True,
            "members": [
                {
                    "registration_number": "25091A0504",
                    "mobile_number": "9876543213",
                    "email": "t2d@rgmcet.edu.in",
                    "github_url": "https://github.com/t2d",
                    "linkedin_url": "https://www.linkedin.com/in/t2d",
                },
                {
                    "registration_number": "25091A0505",
                    "mobile_number": "9876543214",
                    "email": "t2e@rgmcet.edu.in",
                    "github_url": "https://github.com/t2e",
                    "linkedin_url": "https://www.linkedin.com/in/t2e",
                },
            ],
        },
    )
    assert t2b_resp.status_code == 201
    over_cap = client.post(
        "/api/teams/faculty-guide",
        headers=s2d_headers,
        json={"faculty_id": fac_opt["id"]},
    )
    assert over_cap.status_code == 409

    # 4: III Year team sees III Year capacity = 5 (unaffected by II Year's 3 assigned students)
    s3_login = client.post(
        "/api/auth/student/login",
        json={"registration_number": "24091A0501", "password": "15/08/2006"},
    )
    s3_headers = {"Authorization": f"Bearer {s3_login.json()['access_token']}"}
    t3_resp = client.post(
        "/api/teams/submit",
        headers=s3_headers,
        json={
            "team_size": 3,
            "terms_accepted": True,
            "members": [
                {
                    "registration_number": "24091A0501",
                    "mobile_number": "9876543220",
                    "email": "t3a@rgmcet.edu.in",
                    "github_url": "https://github.com/t3a",
                    "linkedin_url": "https://www.linkedin.com/in/t3a",
                },
                {
                    "registration_number": "24091A0502",
                    "mobile_number": "9876543221",
                    "email": "t3b@rgmcet.edu.in",
                    "github_url": "https://github.com/t3b",
                    "linkedin_url": "https://www.linkedin.com/in/t3b",
                },
                {
                    "registration_number": "24091A0503",
                    "mobile_number": "9876543222",
                    "email": "t3c@rgmcet.edu.in",
                    "github_url": "https://github.com/t3c",
                    "linkedin_url": "https://www.linkedin.com/in/t3c",
                },
            ],
        },
    )
    assert t3_resp.status_code == 201
    g3 = client.get("/api/teams/faculty-guide", headers=s3_headers).json()
    assert g3["academic_year"] == "III Year"
    assert g3["faculties"][0]["total_capacity"] == 5
    assert g3["faculties"][0]["remaining_slots"] == 5
