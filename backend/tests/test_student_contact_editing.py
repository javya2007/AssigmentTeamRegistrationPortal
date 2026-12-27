from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import Student, Team, TeamMember
from app.seed import ensure_seed_data
from app.security import hash_secret


def test_leader_only_team_contact_editing():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(
        bind=engine, autocommit=False, autoflush=False, expire_on_commit=False
    )

    with TestingSessionLocal() as db:
        ensure_seed_data(db)
        s1 = Student(
            registration_number="25091A0501",
            name="Leader One",
            date_of_birth=date(2006, 5, 10),
            password_hash=hash_secret("10/05/2006"),
            gender="Male",
            section="A1",
            year="II Year",
        )
        s2 = Student(
            registration_number="25091A0502",
            name="Member Two",
            date_of_birth=date(2006, 6, 10),
            password_hash=hash_secret("10/06/2006"),
            gender="Female",
            section="A1",
            year="II Year",
        )
        s3 = Student(
            registration_number="25091A0503",
            name="Other Team Leader",
            date_of_birth=date(2006, 7, 10),
            password_hash=hash_secret("10/07/2006"),
            gender="Male",
            section="A2",
            year="II Year",
        )
        s4 = Student(
            registration_number="25091A0504",
            name="Other Team Member",
            date_of_birth=date(2006, 8, 10),
            password_hash=hash_secret("10/08/2006"),
            gender="Female",
            section="A2",
            year="II Year",
        )
        db.add_all([s1, s2, s3, s4])
        db.flush()

        t1 = Team(
            team_number="25CSE001",
            group_name="Group A",
            team_size=2,
            leader_student_id=s1.id,
            is_locked=True,
            approval_status="PENDING",
        )
        t2 = Team(
            team_number="25CSE002",
            group_name="Group A",
            team_size=2,
            leader_student_id=s3.id,
            is_locked=True,
            approval_status="PENDING",
        )
        db.add_all([t1, t2])
        db.flush()

        m1 = TeamMember(
            team_id=t1.id,
            student_id=s1.id,
            is_leader=True,
            member_order=1,
            student_name=s1.name,
            registration_number=s1.registration_number,
            gender="Male",
            mobile_number="9876543210",
            email="leader1@example.com",
            section="A1",
            group_name="Group A",
            github_url="https://github.com/leader1",
            linkedin_url="https://www.linkedin.com/in/leader1",
        )
        m2 = TeamMember(
            team_id=t1.id,
            student_id=s2.id,
            is_leader=False,
            member_order=2,
            student_name=s2.name,
            registration_number=s2.registration_number,
            gender="Female",
            mobile_number="9876543211",
            email="member2@example.com",
            section="A1",
            group_name="Group A",
            github_url="https://github.com/member2",
            linkedin_url="https://www.linkedin.com/in/member2",
        )
        m3 = TeamMember(
            team_id=t2.id,
            student_id=s3.id,
            is_leader=True,
            member_order=1,
            student_name=s3.name,
            registration_number=s3.registration_number,
            gender="Male",
            mobile_number="9876543212",
            email="other3@example.com",
            section="A2",
            group_name="Group A",
            github_url="https://github.com/other3",
            linkedin_url="https://www.linkedin.com/in/other3",
        )
        m4 = TeamMember(
            team_id=t2.id,
            student_id=s4.id,
            is_leader=False,
            member_order=2,
            student_name=s4.name,
            registration_number=s4.registration_number,
            gender="Female",
            mobile_number="9876543213",
            email="other4@example.com",
            section="A2",
            group_name="Group A",
            github_url="https://github.com/other4",
            linkedin_url="https://www.linkedin.com/in/other4",
        )
        db.add_all([m1, m2, m3, m4])
        db.commit()
        m1_id, m2_id, m3_id = m1.id, m2.id, m3.id

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        l1_hdrs = {
            "Authorization": f"Bearer {client.post('/api/auth/student/login', json={'registration_number': '25091A0501', 'password': '10/05/2006'}).json()['access_token']}"
        }
        m2_hdrs = {
            "Authorization": f"Bearer {client.post('/api/auth/student/login', json={'registration_number': '25091A0502', 'password': '10/06/2006'}).json()['access_token']}"
        }

        # 1. Non-leader member cannot edit -> 403
        non_leader_edit = client.put(
            "/api/student/my-team/contact",
            headers=m2_hdrs,
            json={
                "member_id": m2_id,
                "mobile_number": "9876543299",
                "email": "new2@example.com",
                "github_url": "https://github.com/newmember2",
                "linkedin_url": "https://www.linkedin.com/in/newmember2",
            },
        )
        assert non_leader_edit.status_code == 403

        # 2. Leader cannot edit another team's member -> 403
        cross_team = client.put(
            "/api/student/my-team/contact",
            headers=l1_hdrs,
            json={
                "member_id": m3_id,
                "mobile_number": "9876543299",
                "email": "hack@example.com",
                "github_url": "https://github.com/hacked3",
                "linkedin_url": "https://www.linkedin.com/in/hacked3",
            },
        )
        assert cross_team.status_code == 403

        # 3. Invalid URL / mobile rejected -> 422
        invalid_req = client.put(
            "/api/student/my-team/contact",
            headers=l1_hdrs,
            json={
                "member_id": m1_id,
                "mobile_number": "12345",
                "email": "bad-email",
                "github_url": "https://notgithub.com/foo",
                "linkedin_url": "https://notlinkedin.com/in/foo",
            },
        )
        assert invalid_req.status_code == 422

        # 4. Leader updates their own contact details (member 2 remains untouched)
        ok = client.put(
            "/api/student/my-team/contact",
            headers=l1_hdrs,
            json={
                "member_id": m1_id,
                "mobile_number": "9988776655",
                "email": "leader1.updated@example.com",
                "github_url": "https://github.com/leader1updated",
                "linkedin_url": "https://www.linkedin.com/in/leader1updated",
            },
        )
        assert ok.status_code == 200, ok.text
        data = ok.json()
        assert data["updated_by"] == "25091A0501"
        assert data["updated_at"] is not None
        assert data["members"][0]["mobile_number"] == "9988776655"
        assert data["members"][1]["mobile_number"] == "9876543211"

        # 5. Member 2 sees the updated details
        m2_view = client.get("/api/student/my-team", headers=m2_hdrs)
        assert m2_view.status_code == 200
        assert m2_view.json()["team"]["members"][0]["email"] == "leader1.updated@example.com"
    app.dependency_overrides.clear()
    engine.dispose()
