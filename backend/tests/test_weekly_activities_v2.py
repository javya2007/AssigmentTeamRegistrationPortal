from datetime import date, timedelta
from io import BytesIO

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import (
    Admin,
    Faculty,
    FacultyAccount,
    FacultyTeamAllocation,
    Student,
    Team,
    TeamMember,
)
from app.rate_limit import _memory_buckets
from app.seed import ensure_seed_data
from app.security import hash_secret


def test_weekly_activities_v2_bulk_submit_review_lock_and_admin_monitoring():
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
            admin = Admin(username="admin_w2", password_hash=hash_secret("Admin@123"))
            db.add(admin)
        else:
            admin.username = "admin_w2"
            admin.password_hash = hash_secret("Admin@123")

        s1 = Student(
            registration_number="25091A0501",
            name="Lead One",
            date_of_birth=date(2007, 1, 1),
            password_hash=hash_secret("01/01/2007"),
            gender="Male",
            section="A1",
            year="II Year",
        )
        s2 = Student(
            registration_number="25091A0502",
            name="Member Two",
            date_of_birth=date(2007, 1, 2),
            password_hash=hash_secret("02/01/2007"),
            gender="Female",
            section="A1",
            year="II Year",
        )
        s3 = Student(
            registration_number="24091A0501",
            name="Lead Three",
            date_of_birth=date(2006, 1, 1),
            password_hash=hash_secret("01/01/2006"),
            gender="Male",
            section="A2",
            year="III Year",
        )
        fac = Faculty(
            faculty_code="FAC991",
            original_serial_number=1,
            name="Dr. Weekly V2",
            designation="Professor",
            department="CSE",
            status="Active",
            max_teams=10,
        )
        db.add_all([s1, s2, s3, fac])
        db.flush()

        acc = FacultyAccount(
            faculty_id=fac.id,
            faculty_name=fac.name,
            username="wv2@rgmcet.edu.in",
            password_hash=hash_secret("Pass@1234"),
            role="faculty",
            is_active=True,
            must_change_password=False,
        )
        t1 = Team(
            team_number="25CSE010",
            group_name="Group A",
            team_size=2,
            leader_student_id=s1.id,
            approval_status="APPROVED",
            is_locked=True,
        )
        t2 = Team(
            team_number="24CSE010",
            group_name="Group A",
            team_size=2,
            leader_student_id=s3.id,
            approval_status="APPROVED",
            is_locked=True,
        )
        db.add_all([acc, t1, t2])
        db.flush()

        db.add_all(
            [
                TeamMember(
                    team_id=t1.id,
                    student_id=s1.id,
                    is_leader=True,
                    member_order=1,
                    student_name=s1.name,
                    registration_number=s1.registration_number,
                    gender=s1.gender,
                    section=s1.section,
                    mobile_number="9876543210",
                    email="s1@rgmcet.edu.in",
                    group_name="Group A",
                    github_url="https://github.com/s1",
                    linkedin_url="https://linkedin.com/in/s1",
                ),
                TeamMember(
                    team_id=t1.id,
                    student_id=s2.id,
                    is_leader=False,
                    member_order=2,
                    student_name=s2.name,
                    registration_number=s2.registration_number,
                    gender=s2.gender,
                    section=s2.section,
                    mobile_number="9876543211",
                    email="s2@rgmcet.edu.in",
                    group_name="Group A",
                    github_url="https://github.com/s2",
                    linkedin_url="https://linkedin.com/in/s2",
                ),
                TeamMember(
                    team_id=t2.id,
                    student_id=s3.id,
                    is_leader=True,
                    member_order=1,
                    student_name=s3.name,
                    registration_number=s3.registration_number,
                    gender=s3.gender,
                    section=s3.section,
                    mobile_number="9876543212",
                    email="s3@rgmcet.edu.in",
                    group_name="Group A",
                    github_url="https://github.com/s3",
                    linkedin_url="https://linkedin.com/in/s3",
                ),
                FacultyTeamAllocation(faculty_id=fac.id, team_id=t1.id, allocated_by="admin"),
                FacultyTeamAllocation(faculty_id=fac.id, team_id=t2.id, allocated_by="admin"),
            ]
        )
        db.commit()
        t1_id, t2_id = t1.id, t2.id

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        today = date.today()
        with TestClient(app) as client:
            f_hdrs = {
                "Authorization": f"Bearer {client.post('/api/faculty/login', json={'username': 'wv2@rgmcet.edu.in', 'password': 'Pass@1234'}).json()['access_token']}"
            }
            l1_hdrs = {
                "Authorization": f"Bearer {client.post('/api/auth/student/login', json={'registration_number': '25091A0501', 'password': '01/01/2007'}).json()['access_token']}"
            }
            m2_hdrs = {
                "Authorization": f"Bearer {client.post('/api/auth/student/login', json={'registration_number': '25091A0502', 'password': '02/01/2007'}).json()['access_token']}"
            }
            adm_hdrs = {
                "Authorization": f"Bearer {client.post('/api/auth/admin/login', json={'username': 'admin_w2', 'password': 'Admin@123'}).json()['access_token']}"
            }

            # 1. Bulk assign Week 1 to both teams
            bulk = client.post(
                "/api/faculty/weekly-activities/bulk",
                headers=f_hdrs,
                json={
                    "team_ids": [t1_id, t2_id],
                    "week_number": 1,
                    "title": "Architecture & Proposal",
                    "description": "Prepare system design",
                    "expected_work": "PDF + Repo",
                    "requirements": "Include ER diagram",
                    "instructions": "Submit before Friday",
                    "start_date": str(today),
                    "due_date": str(today + timedelta(days=1)),
                },
            )
            assert bulk.status_code == 201
            assert len(bulk.json()) == 2
            a1_id = next(a["id"] for a in bulk.json() if a["team_id"] == t1_id)
            a2_id = next(a["id"] for a in bulk.json() if a["team_id"] == t2_id)
            assert bulk.json()[0]["due_soon"] is True

            # 2. Non-leader cannot submit -> 403
            forb = client.post(
                f"/api/student/my-team/weekly-activities/{a1_id}/submit",
                headers=m2_hdrs,
                data={"progress_description": "Trying", "work_completed": "Work"},
            )
            assert forb.status_code == 403

            # 3. Leader submits multipart with PDF attachment
            pdf_bytes = b"%PDF-1.4\n%test\n"
            sub = client.post(
                f"/api/student/my-team/weekly-activities/{a1_id}/submit",
                headers=l1_hdrs,
                data={
                    "progress_description": "Completed ER diagram",
                    "work_completed": "Schema and API draft",
                    "github_url": "https://github.com/team/repo",
                },
                files={"document": ("design.pdf", BytesIO(pdf_bytes), "application/pdf")},
            )
            assert sub.status_code == 200
            assert sub.json()["current_status"] == "SUBMITTED"
            assert len(sub.json()["attachments"]) == 1

            # 4. Faculty REQUEST_REVISION without remarks -> 422
            bad_rev = client.post(
                f"/api/faculty/weekly-activities/{a1_id}/review",
                headers=f_hdrs,
                json={"decision": "REQUEST_REVISION", "faculty_remarks": ""},
            )
            assert bad_rev.status_code == 422

            # 5. Faculty REQUEST_REVISION with remarks -> REVISION_REQUIRED
            req_rev = client.post(
                f"/api/faculty/weekly-activities/{a1_id}/review",
                headers=f_hdrs,
                json={"decision": "REQUEST_REVISION", "faculty_remarks": "Add sequence diagram"},
            )
            assert req_rev.status_code == 200
            assert req_rev.json()["current_status"] == "REVISION_REQUIRED"

            # 6. Faculty APPROVE with lock -> COMPLETED & locked (409 on further student edit)
            app_rev = client.post(
                f"/api/faculty/weekly-activities/{a1_id}/review",
                headers=f_hdrs,
                json={"decision": "APPROVE", "faculty_remarks": "Looks great", "lock_submission": True},
            )
            assert app_rev.status_code == 200
            assert app_rev.json()["current_status"] == "COMPLETED"
            assert app_rev.json()["is_locked"] is True

            locked_try = client.post(
                f"/api/student/my-team/weekly-activities/{a1_id}/submit",
                headers=l1_hdrs,
                data={"progress_description": "Edit after lock", "work_completed": "More"},
            )
            assert locked_try.status_code == 409

            # 7. Admin monitoring shows 2 assigned, 1 completed (50.0%)
            mon = client.get("/api/admin/weekly-activity-monitoring", headers=adm_hdrs)
            assert mon.status_code == 200
            assert mon.json()["total_activities_assigned"] == 2
            assert mon.json()["completed_activities"] == 1
            assert mon.json()["completion_percentage"] == 50.0

            # 8. Faculty deletes a2
            d = client.delete(f"/api/faculty/weekly-activities/{a2_id}", headers=f_hdrs)
            assert d.status_code == 200
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
