from datetime import date
from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import (
    Admin,
    Faculty,
    FacultyTeamAllocation,
    FacultyVisit,
    ProjectTitleSubmission,
    Student,
    Team,
    TeamMember,
    WeeklyActivity,
    WeeklyProgress,
)
from app.rate_limit import _memory_buckets
from app.seed import ensure_seed_data
from app.security import hash_secret


def test_admin_monitoring_overview_and_portal_activity_excel():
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

        admin = db.query(Admin).first()
        if admin is None:
            admin = Admin(username="admin_test", password_hash=hash_secret("Admin@123"))
            db.add(admin)
        else:
            admin.username = "admin_test"
            admin.password_hash = hash_secret("Admin@123")

        f = Faculty(
            faculty_code="FAC801",
            original_serial_number=1,
            name="Dr. Admin Report Faculty",
            designation="Professor",
            department="CSE",
            status="Active",
            max_teams=10,
        )
        db.add(f)

        s2 = Student(
            registration_number="25091A0501",
            name="Second Year Lead",
            date_of_birth=date(2007, 1, 1),
            password_hash=hash_secret("01/01/2007"),
            gender="Male",
            section="A1",
            year="II Year",
        )
        s3 = Student(
            registration_number="24091A0501",
            name="Third Year Lead",
            date_of_birth=date(2006, 1, 1),
            password_hash=hash_secret("01/01/2006"),
            gender="Female",
            section="A2",
            year="III Year",
        )
        db.add_all([s2, s3])
        db.flush()

        t2 = Team(
            team_number="25CSE001",
            group_name="Group A",
            team_size=2,
            leader_student_id=s2.id,
            approval_status="APPROVED",
            is_locked=True,
        )
        t3 = Team(
            team_number="24CSE001",
            group_name="Group A",
            team_size=2,
            leader_student_id=s3.id,
            approval_status="PENDING",
            is_locked=True,
        )
        db.add_all([t2, t3])
        db.flush()

        db.add_all(
            [
                ProjectTitleSubmission(
                    team_id=t2.id,
                    version=1,
                    title="Smart Attendance AI",
                    status="APPROVED",
                    submitted_by=s2.registration_number,
                ),
                ProjectTitleSubmission(
                    team_id=t3.id,
                    version=1,
                    title="Campus Route Optimizer",
                    status="PENDING_REVIEW",
                    submitted_by=s3.registration_number,
                ),
            ]
        )

        db.add_all(
            [
                TeamMember(
                    team_id=t2.id,
                    student_id=s2.id,
                    is_leader=True,
                    member_order=1,
                    student_name=s2.name,
                    registration_number=s2.registration_number,
                    gender=s2.gender,
                    section=s2.section,
                    mobile_number="9876543210",
                    email="s2@rgmcet.edu.in",
                    group_name="Group A",
                    github_url="https://github.com/s2",
                    linkedin_url="https://linkedin.com/in/s2",
                ),
                TeamMember(
                    team_id=t3.id,
                    student_id=s3.id,
                    is_leader=True,
                    member_order=1,
                    student_name=s3.name,
                    registration_number=s3.registration_number,
                    gender=s3.gender,
                    section=s3.section,
                    mobile_number="9876543211",
                    email="s3@rgmcet.edu.in",
                    group_name="Group A",
                    github_url="https://github.com/s3",
                    linkedin_url="https://linkedin.com/in/s3",
                ),
                FacultyTeamAllocation(faculty_id=f.id, team_id=t2.id, allocated_by="admin"),
                FacultyTeamAllocation(faculty_id=f.id, team_id=t3.id, allocated_by="admin"),
            ]
        )

        act = WeeklyActivity(
            faculty_id=f.id,
            team_id=t2.id,
            week_number=1,
            title="Architecture Review",
            description="Submit initial architecture diagram",
            expected_work="PDF + repo link",
            start_date=date(2026, 12, 1),
            due_date=date(2026, 12, 10),
        )
        db.add(act)
        db.flush()

        db.add(
            WeeklyProgress(
                activity_id=act.id,
                team_id=t2.id,
                status="COMPLETED",
                work_summary="Uploaded architecture diagram",
                submitted_by=s2.registration_number,
            )
        )
        db.add(
            FacultyVisit(
                faculty_id=f.id,
                team_id=t2.id,
                file_name="visit.png",
                content_type="image/png",
                file_size_bytes=20,
                image_data=b"\x89PNG\r\n\x1a\n" + b"\x00" * 12,
                gps_status="DEVICE_PROVIDED",
                device_latitude=15.48,
                device_longitude=78.48,
                remarks="Good progress",
            )
        )
        db.commit()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            login_res = client.post(
                "/api/auth/admin/login",
                json={"username": "admin_test", "password": "Admin@123"},
            )
            assert login_res.status_code == 200
            headers = {"Authorization": f"Bearer {login_res.json()['access_token']}"}

            mon_res = client.get("/api/admin/monitoring-overview", headers=headers)
            assert mon_res.status_code == 200
            body = mon_res.json()
            assert body["second_year_teams"] == 1
            assert body["third_year_teams"] == 1
            assert body["titles_approved"] == 1
            assert body["titles_pending"] == 1
            assert body["total_weekly_activities"] == 1
            assert body["activities_completed"] == 1
            assert body["total_visit_records"] == 1
            assert body["teams_with_visits"] == 1
            assert body["teams_without_visits"] == 1
            assert len(body["recent_visits"]) == 1
            assert body["recent_visits"][0]["team_number"] == "25CSE001"

            xlsx_res = client.get(
                "/api/admin/reports/Portal_Activity_Summary.xlsx", headers=headers
            )
            assert xlsx_res.status_code == 200
            wb = load_workbook(BytesIO(xlsx_res.content))
            assert wb.sheetnames == ["Project_Titles", "Weekly_Activities", "Faculty_Visits"]
            assert wb["Project_Titles"].max_row == 3
            assert wb["Weekly_Activities"].max_row == 2
            assert wb["Faculty_Visits"].max_row == 2

            # Phase 3: Faculty Monitoring Analytics & 4 new Excel reports
            fa_res = client.get("/api/admin/faculty-monitoring-analytics", headers=headers)
            assert fa_res.status_code == 200
            fa = fa_res.json()
            assert fa["total_allocated_teams"] == 2
            assert fa["total_projects"] == 2
            assert fa["approved_teams"] == 1
            assert fa["pending_approvals"] == 1
            assert len(fa["faculty_rows"]) == 1
            assert fa["faculty_rows"][0]["approval_percentage"] == 50.0
            assert len(fa["project_status_distribution"]) == 10

            fa_y2 = client.get(
                "/api/admin/faculty-monitoring-analytics?academic_year=Second%20Year",
                headers=headers,
            )
            assert fa_y2.status_code == 200
            assert fa_y2.json()["total_allocated_teams"] == 1
            assert fa_y2.json()["approved_teams"] == 1

            for rpt in [
                "Faculty_Meeting_Report.xlsx",
                "Faculty_Approval_Report.xlsx",
                "Project_Progress_Report.xlsx",
                "Faculty_Wise_Team_Allocation_Report.xlsx",
            ]:
                r = client.get(f"/api/admin/reports/{rpt}", headers=headers)
                assert r.status_code == 200
                r_wb = load_workbook(BytesIO(r.content))
                assert len(r_wb.sheetnames) >= 1
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
