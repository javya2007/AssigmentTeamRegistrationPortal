from datetime import date
from io import BytesIO

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import (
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


def test_faculty_second_and_third_year_filters():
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

        f = Faculty(
            faculty_code="FAC701",
            original_serial_number=1,
            name="Dr. Year Filter Faculty",
            designation="Professor",
            department="CSE",
            status="Active",
            max_teams=10,
        )
        db.add(f)
        db.flush()

        fa = FacultyAccount(
            faculty_id=f.id,
            faculty_name=f.name,
            username="yearfilter@rgmcet.edu.in",
            password_hash=hash_secret("StrongPass123!"),
            role="faculty",
            is_active=True,
            must_change_password=False,
        )
        db.add(fa)

        s2 = Student(
            registration_number="25091A0501",
            name="Second Year Student",
            date_of_birth=date(2007, 1, 1),
            password_hash=hash_secret("01/01/2007"),
            gender="Male",
            section="A1",
            year="II Year",
        )
        s3 = Student(
            registration_number="24091A0501",
            name="Third Year Student",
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
            approval_status="APPROVED",
            is_locked=True,
        )
        db.add_all([t2, t3])
        db.flush()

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
        db.commit()
        t2_id, t3_id = t2.id, t3.id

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
                "/api/faculty/login",
                json={"username": "yearfilter@rgmcet.edu.in", "password": "StrongPass123!"},
            )
            assert login_res.status_code == 200
            headers = {"Authorization": f"Bearer {login_res.json()['access_token']}"}

            # 1. All teams
            all_res = client.get("/api/faculty/my-teams", headers=headers)
            assert all_res.status_code == 200
            assert {t["team_number"] for t in all_res.json()} == {"25CSE001", "24CSE001"}

            # 2. Second Year filter
            y2_res = client.get(
                "/api/faculty/my-teams?academic_year=Second%20Year", headers=headers
            )
            assert y2_res.status_code == 200
            assert [t["team_number"] for t in y2_res.json()] == ["25CSE001"]

            # 3. Third Year filter
            y3_res = client.get(
                "/api/faculty/my-teams?academic_year=Third%20Year", headers=headers
            )
            assert y3_res.status_code == 200
            assert [t["team_number"] for t in y3_res.json()] == ["24CSE001"]

            # 4. Create weekly activities for both years and filter
            for tid, title in [(t2_id, "Y2 Milestone"), (t3_id, "Y3 Milestone")]:
                res = client.post(
                    "/api/faculty/weekly-activities",
                    headers=headers,
                    json={
                        "team_id": tid,
                        "week_number": 1,
                        "title": title,
                        "description": "Milestone description",
                        "expected_work": "Work",
                        "start_date": "2026-12-20",
                        "due_date": "2026-12-28",
                    },
                )
                assert res.status_code == 201

            act_y2 = client.get(
                "/api/faculty/weekly-activities?academic_year=Second%20Year", headers=headers
            )
            assert act_y2.status_code == 200
            assert [a["title"] for a in act_y2.json()["activities"]] == ["Y2 Milestone"]

            # 5. Upload a visit for Third Year team and verify visit year filter
            png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
            up = client.post(
                "/api/faculty/visits",
                headers=headers,
                data={"team_id": str(t3_id), "remarks": "Third year check-in"},
                files={"photo": ("visit.png", BytesIO(png_bytes), "image/png")},
            )
            assert up.status_code == 201

            vis_y2 = client.get(
                "/api/faculty/visits?academic_year=Second%20Year", headers=headers
            )
            assert vis_y2.status_code == 200
            assert vis_y2.json()["total_assigned_teams"] == 1
            assert vis_y2.json()["total_visit_records"] == 0

            vis_y3 = client.get(
                "/api/faculty/visits?academic_year=Third%20Year", headers=headers
            )
            assert vis_y3.status_code == 200
            assert vis_y3.json()["total_assigned_teams"] == 1
            assert vis_y3.json()["total_visit_records"] == 1
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
