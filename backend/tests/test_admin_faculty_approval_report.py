"""Tests for Admin-only read-only Faculty Approval Report endpoints and Excel export."""
from datetime import date, datetime, timezone
from io import BytesIO
from pathlib import Path
import sys

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database import Base, get_db
from app.main import app
from app.models import (
    Admin,
    Faculty,
    FacultySelectionHistory,
    FacultyTeamAllocation,
    PortalServerConfig,
    Student,
    Team,
    TeamMember,
)
from app.security import create_access_token


EXPECTED_SHEETS = [
    "Faculty Approval Summary",
    "Second Year Approved Teams",
    "Third Year Approved Teams",
    "Approved 2P Teams",
    "Approved 3P Teams",
    "Approved 4P Teams",
    "Pending Teams",
    "Rejected Teams",
    "Final Accepted Teams",
]


@pytest.fixture()
def report_env(tmp_path):
    db_file = tmp_path / "approval_report.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    def _override_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    db = Session()
    try:
        db.add(PortalServerConfig(id=1, portal_status="RUNNING", faculty_selection_status="RUNNING"))
        admin = Admin(username="rep_admin", email="rep_admin@rgmcet.edu.in", full_name="Report Admin", password_hash="x", is_active=True)
        fac1 = Faculty(faculty_code="FAC001", original_serial_number=1, name="Dr. Alpha", department="CSE", designation="Professor", email="alpha@rgmcet.edu.in", status="Active", ii_year_capacity=12, iii_year_capacity=12)
        fac2 = Faculty(faculty_code="FAC002", original_serial_number=2, name="Dr. Beta", department="CSE", designation="Asst. Professor", email="beta@rgmcet.edu.in", status="Active", ii_year_capacity=10, iii_year_capacity=10)
        db.add_all([admin, fac1, fac2])
        db.flush()

        def add_team(team_no, size, yr, st, final=False, fac=None):
            sem = "II-II" if yr == "II Year" else "III-II"
            stus = []
            for i in range(1, size + 1):
                reg = f"{team_no}S{i}"
                s = Student(
                    name=f"Stu {reg}",
                    registration_number=reg,
                    date_of_birth=date(2005, 1, 1),
                    password_hash="x",
                    gender="Male" if i % 2 else "Female",
                    section="A1",
                    group_name="A",
                    year=yr,
                    semester=sem,
                    branch="CSE",
                )
                db.add(s)
                stus.append(s)
            db.flush()
            now = datetime.now(timezone.utc)
            t = Team(
                team_number=team_no,
                group_name="Group A",
                team_size=size,
                leader_student_id=stus[0].id,
                approval_status=st,
                approved_at=now if st == "APPROVED" else None,
                rejected_at=now if st == "REJECTED" else None,
                rejection_reason="Topic issue" if st == "REJECTED" else None,
                is_final_accepted=final,
                final_accepted_at=now if final else None,
            )
            db.add(t)
            db.flush()
            for idx, s in enumerate(stus, 1):
                db.add(TeamMember(
                    team_id=t.id,
                    student_id=s.id,
                    is_leader=(idx == 1),
                    member_order=idx,
                    student_name=s.name,
                    registration_number=s.registration_number,
                    gender=s.gender,
                    mobile_number=f"91{abs(hash(s.registration_number)) % 100000000:08d}",
                    email=f"{s.registration_number.lower()}@rgmcet.edu.in",
                    section="A1",
                    group_name="Group A",
                    github_url=f"https://github.com/{s.registration_number.lower()}",
                    linkedin_url=f"https://linkedin.com/in/{s.registration_number.lower()}",
                ))
            if fac is not None:
                db.add(FacultyTeamAllocation(faculty_id=fac.id, team_id=t.id, allocated_by="test"))
            return t, stus[0]

        # fac1: II Year has 2P final-accepted + 3P approved + 4P pending; III Year has 4P approved
        add_team("25CSE001", 2, "II Year", "APPROVED", final=True, fac=fac1)
        add_team("25CSE002", 3, "II Year", "APPROVED", final=False, fac=fac1)
        add_team("25CSE003", 4, "II Year", "PENDING", final=False, fac=fac1)
        add_team("24CSE001", 4, "III Year", "APPROVED", final=False, fac=fac1)
        t_hist_rej, stu1 = add_team("24CSE002", 2, "III Year", "PENDING", final=False, fac=fac2)
        # Historical rejection by fac1 for 24CSE002 (re-selected fac2)
        db.add(FacultySelectionHistory(
            team_id=t_hist_rej.id,
            faculty_id=fac1.id,
            selected_by_reg=stu1.registration_number,
            approval_status="REJECTED",
            rejection_reason="Moved to another guide",
            decided_at=datetime.now(timezone.utc),
            is_active=False,
        ))
        db.commit()
        client = TestClient(app)
        yield client, admin, fac1, fac2, stu1
    finally:
        db.close()
        app.dependency_overrides.clear()
        engine.dispose()


def test_faculty_approval_report_rbac_counts_detail_excel_and_cors(report_env):
    client, admin, fac1, fac2, stu1 = report_env
    admin_headers = {"Authorization": f"Bearer {create_access_token(admin.username, 'admin')}"}
    student_headers = {"Authorization": f"Bearer {create_access_token(stu1.registration_number, 'student')}"}

    # Unauthenticated -> 401; student -> 403
    assert client.get("/api/admin/reports/faculty-approvals").status_code == 401
    assert client.get("/api/admin/reports/faculty-approvals", headers=student_headers).status_code == 403
    assert client.get("/api/admin/reports/faculty-approvals/export", headers=student_headers).status_code == 403

    # Summary counts (no double count of FINAL ACCEPTED + APPROVED)
    r = client.get("/api/admin/reports/faculty-approvals", headers=admin_headers)
    assert r.status_code == 200, r.text
    data = r.json()
    s = data["summary"]
    assert s["total_faculty"] == 2
    assert s["faculty_with_approved_teams"] == 1
    assert s["faculty_without_approved_teams"] == 1
    assert s["total_approved_teams"] == 3
    assert s["total_approved_students"] == 9  # 2 + 3 + 4
    assert s["approved_2p_teams"] == 1
    assert s["approved_3p_teams"] == 1
    assert s["approved_4p_teams"] == 1
    assert s["final_accepted_teams"] == 1
    assert s["pending_teams"] == 2  # 25CSE003 (fac1) + 24CSE002 (fac2)
    assert s["rejected_teams"] == 1  # historical rejection by fac1

    # Independent academic year filtering
    sy = client.get("/api/admin/reports/faculty-approvals?academic_year=Second%20Year", headers=admin_headers).json()["summary"]
    assert sy["total_approved_teams"] == 2 and sy["total_approved_students"] == 5 and sy["final_accepted_teams"] == 1
    ty = client.get("/api/admin/reports/faculty-approvals?academic_year=Third%20Year", headers=admin_headers).json()["summary"]
    assert ty["total_approved_teams"] == 1 and ty["total_approved_students"] == 4 and ty["rejected_teams"] == 1

    # Detail endpoint includes historical rejection for fac1 and groups approved teams by 2P/3P/4P
    det = client.get(f"/api/admin/reports/faculty-approvals/{fac1.id}", headers=admin_headers)
    assert det.status_code == 200, det.text
    dd = det.json()
    assert len(dd["approved_2p"]) == 1
    assert len(dd["approved_3p"]) == 1
    assert len(dd["approved_4p"]) == 1
    assert len(dd["pending_teams"]) == 1
    assert len(dd["rejected_teams"]) == 1 and dd["rejected_teams"][0]["team_number"] == "24CSE002"

    # Excel export has all 9 required worksheets
    exp = client.get("/api/admin/reports/faculty-approvals/export", headers=admin_headers)
    assert exp.status_code == 200
    assert "spreadsheetml" in exp.headers["content-type"]
    wb = load_workbook(BytesIO(exp.content))
    assert wb.sheetnames == EXPECTED_SHEETS
    assert wb["Approved 2P Teams"].max_row == 2  # header + 1 row
    assert wb["Approved 3P Teams"].max_row == 2
    assert wb["Approved 4P Teams"].max_row == 2
    assert wb["Final Accepted Teams"].max_row == 2
    assert wb["Rejected Teams"].max_row == 2

    # OPTIONS preflight check (uses configured local/default origin from settings)
    pre = client.options(
        "/api/admin/reports/faculty-approvals",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "Authorization",
        },
    )
    assert pre.status_code in (200, 204)
    assert pre.headers.get("access-control-allow-origin") == "http://localhost:5173"

    # Request coverage analytics (distinct teams; no double counting)
    cov = data["request_coverage"]["all_years"]
    assert cov["total_registered_teams"] == 5
    assert cov["requests_submitted_teams"] == 5
    assert cov["requests_not_submitted_teams"] == 0
    assert cov["active_request_teams"] == 5
    assert cov["needs_reselection_teams"] == 0
    assert cov["final_accepted_teams"] == 1
    assert cov["awaiting_final_acceptance_teams"] == 2
    assert cov["request_submission_pct"] == 100.0
    assert cov["approval_pct"] == 60.0

    # Clickable team list endpoint RBAC & bucket filters
    assert client.get("/api/admin/reports/faculty-approvals/teams").status_code == 401
    assert client.get("/api/admin/reports/faculty-approvals/teams", headers=student_headers).status_code == 403
    await_res = client.get(
        "/api/admin/reports/faculty-approvals/teams?bucket=awaiting_final_acceptance",
        headers=admin_headers,
    )
    assert await_res.status_code == 200
    assert await_res.json()["total"] == 2
    never_res = client.get(
        "/api/admin/reports/faculty-approvals/teams?bucket=never_submitted",
        headers=admin_headers,
    )
    assert never_res.status_code == 200 and never_res.json()["total"] == 0
    fin_res = client.get(
        "/api/admin/reports/faculty-approvals/teams?bucket=final_accepted",
        headers=admin_headers,
    )
    assert fin_res.status_code == 200 and fin_res.json()["total"] == 1
