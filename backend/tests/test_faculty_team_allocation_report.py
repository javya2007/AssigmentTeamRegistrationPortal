"""Verify Faculty-Wise Team Allocation Report (merged cells, II-II/III-II split, unallocated, Excel & PDF)."""
from datetime import date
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
    FacultyTeamAllocation,
    PortalServerConfig,
    Student,
    Team,
    TeamMember,
)
from app.security import create_access_token


@pytest.fixture()
def alloc_env(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'fac_team_alloc_report.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    def _override():
        s = Session()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override
    db = Session()
    try:
        db.add(PortalServerConfig(id=1, portal_status="RUNNING", faculty_selection_status="RUNNING"))
        admin = Admin(username="alloc_admin", email="aa@rgmcet.edu.in", full_name="Admin", password_hash="x", is_active=True)
        fac1 = Faculty(faculty_code="FAC001", original_serial_number=1, name="Dr. Rao", department="CSE", designation="Professor", email="rao@rgmcet.edu.in", status="Active")
        fac2 = Faculty(faculty_code="FAC002", original_serial_number=2, name="Mrs. Devi", department="CSE", designation="Asst. Prof", email="devi@rgmcet.edu.in", status="Active")
        db.add_all([admin, fac1, fac2])
        db.flush()

        def add_team(tn, sz, yr, sem, fac=None):
            stus = []
            for i in range(1, sz + 1):
                reg = f"{tn}S{i}"
                s = Student(
                    name=f"Student {reg}",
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
            t = Team(team_number=tn, group_name="Group A", team_size=sz, leader_student_id=stus[0].id)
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
                    mobile_number=f"92{abs(hash(s.registration_number)) % 100000000:08d}",
                    email=f"{s.registration_number.lower()}@rgmcet.edu.in",
                    section="A1",
                    group_name="Group A",
                    github_url=f"https://github.com/{s.registration_number.lower()}",
                    linkedin_url=f"https://linkedin.com/in/{s.registration_number.lower()}",
                ))
            if fac is not None:
                db.add(FacultyTeamAllocation(faculty_id=fac.id, team_id=t.id, allocated_by="test"))
            return t, stus[0]

        # II-II: fac1 has 2P + 3P (5 rows merged under Dr. Rao); unallocated has 4P
        add_team("25CSE001", 2, "II Year", "II-II", fac=fac1)
        add_team("25CSE002", 3, "II Year", "II-II", fac=fac1)
        add_team("25CSE003", 4, "II Year", "II-II", fac=None)
        # III-II: fac2 has 4P; unallocated has 2P
        add_team("24CSE001", 4, "III Year", "III-II", fac=fac2)
        _, s_un = add_team("24CSE002", 2, "III Year", "III-II", fac=None)
        db.commit()

        yield TestClient(app), admin, fac1, fac2, s_un
    finally:
        db.close()
        app.dependency_overrides.clear()
        engine.dispose()


def test_faculty_team_allocation_report_json_excel_pdf_and_rbac(alloc_env):
    client, admin, fac1, fac2, s_un = alloc_env
    admin_h = {"Authorization": f"Bearer {create_access_token(admin.username, 'admin')}"}
    stu_h = {"Authorization": f"Bearer {create_access_token(s_un.registration_number, 'student')}"}

    assert client.get("/api/admin/reports/faculty-team-allocations").status_code == 401
    assert client.get("/api/admin/reports/faculty-team-allocations", headers=stu_h).status_code == 403
    assert client.get("/api/admin/reports/faculty-team-allocations/export", headers=stu_h).status_code == 403

    r = client.get("/api/admin/reports/faculty-team-allocations", headers=admin_h)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["ii_ii"]["summary"]["allocated_teams"] == 2
    assert d["ii_ii"]["summary"]["allocated_students"] == 5
    assert d["ii_ii"]["summary"]["unallocated_teams"] == 1
    assert d["iii_ii"]["summary"]["allocated_teams"] == 1
    assert d["iii_ii"]["summary"]["allocated_students"] == 4
    assert d["iii_ii"]["summary"]["unallocated_teams"] == 1

    # Filter by faculty
    rf = client.get(f"/api/admin/reports/faculty-team-allocations?faculty_id={fac1.id}", headers=admin_h).json()
    assert [g["faculty_id"] for g in rf["ii_ii"]["faculty_groups"]] == [fac1.id]
    assert rf["iii_ii"]["faculty_groups"] == []
    assert rf["ii_ii"]["unallocated_teams"] == []

    # Search by registration number returns complete team with all members
    rs = client.get("/api/admin/reports/faculty-team-allocations?search=25CSE002S3", headers=admin_h).json()
    assert len(rs["ii_ii"]["faculty_groups"][0]["teams"]) == 1
    assert len(rs["ii_ii"]["faculty_groups"][0]["teams"][0]["members"]) == 3

    # Excel export preserves merged Faculty Name, Team Number, Size, Approval Status, Rejection Reason, Remarks
    rx = client.get("/api/admin/reports/faculty-team-allocations/export?format=xlsx", headers=admin_h)
    assert rx.status_code == 200
    wb = load_workbook(BytesIO(rx.content))
    assert wb.sheetnames == [
        "II-II Allocated Teams",
        "III-II Allocated Teams",
        "Unallocated II-II Teams",
        "Unallocated III-II Teams",
    ]
    ws_ii = wb["II-II Allocated Teams"]
    assert "Generated:" in str(ws_ii.cell(row=1, column=1).value)
    assert [ws_ii.cell(row=2, column=c).value for c in range(1, 12)] == [
        "Faculty Name",
        "Team Number",
        "Academic Year",
        "Section",
        "Team Size",
        "Registration Number",
        "Student Name",
        "Gender",
        "Faculty Approval Status",
        "Rejection Reason",
        "Faculty Remarks",
    ]
    assert ws_ii.freeze_panes == "A3"
    assert ws_ii.auto_filter.ref is not None
    merged_ii = {str(rng) for rng in ws_ii.merged_cells.ranges}
    assert "A3:A7" in merged_ii  # Dr. Rao spans 2P (rows 3-4) + 3P (rows 5-7)
    assert "B3:B4" in merged_ii  # 25CSE001 merged across 2 members
    assert "B5:B7" in merged_ii  # 25CSE002 merged across 3 members
    assert "E3:E4" in merged_ii
    assert "I3:I4" in merged_ii and "I5:I7" in merged_ii
    assert "J3:J4" in merged_ii and "K5:K7" in merged_ii
    assert ws_ii.cell(row=3, column=9).value == "Pending"
    merged_un = {str(rng) for rng in wb["Unallocated II-II Teams"].merged_cells.ranges}
    assert "A3:A6" in merged_un  # 4P unallocated team merged across 4 members

    # Separate II-II and III-II Excel exports
    rx_ii = client.get("/api/admin/reports/faculty-team-allocations/export?format=xlsx&academic_year=II-II", headers=admin_h)
    assert load_workbook(BytesIO(rx_ii.content)).sheetnames == ["II-II Allocated Teams", "Unallocated II-II Teams"]
    rx_iii = client.get("/api/admin/reports/faculty-team-allocations/export?format=xlsx&academic_year=III-II", headers=admin_h)
    assert load_workbook(BytesIO(rx_iii.content)).sheetnames == ["III-II Allocated Teams", "Unallocated III-II Teams"]

    # PDF export returns valid PDF bytes
    rp = client.get("/api/admin/reports/faculty-team-allocations/export?format=pdf", headers=admin_h)
    assert rp.status_code == 200
    assert "application/pdf" in rp.headers["content-type"]
    assert rp.content.startswith(b"%PDF-")
