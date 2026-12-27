from datetime import date
from io import BytesIO
import struct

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


def _build_minimal_jpeg_with_exif() -> bytes:
    """Create a tiny valid JPEG with an EXIF APP1 block containing GPS + DateTimeOriginal."""
    # Little-endian TIFF header
    # IFD0 at offset 8: 1 entry (ExifIFD=0x8769) + 1 entry (GPSInfo=0x8825) -> 2 entries
    # IFD0 size = 2 + 2*12 + 4 = 30 -> ExifIFD at 38, GPSInfo at 60
    dt_bytes = b"2026:12:27 14:30:00\x00"  # 20 bytes
    # ExifIFD at 38: 1 entry (DateTimeOriginal=0x9003, type=2 ASCII, count=20)
    # ExifIFD size = 2 + 12 + 4 = 18 -> dt_bytes at 56..76
    # GPSIFD at 76: 4 entries (LatRef='N', Lat=3 rationals, LonRef='E', Lon=3 rationals)
    # GPSIFD size = 2 + 4*12 + 4 = 54 -> data starts at 130
    # Lat rationals (24 bytes at 130..154), Lon rationals (24 bytes at 154..178)
    tiff = bytearray()
    tiff += b"II" + struct.pack("<HI", 42, 8)
    # IFD0 (at 8)
    tiff += struct.pack("<H", 2)
    tiff += struct.pack("<HHII", 0x8769, 4, 1, 38)
    tiff += struct.pack("<HHII", 0x8825, 4, 1, 76)
    tiff += struct.pack("<I", 0)
    # ExifIFD (at 38)
    tiff += struct.pack("<H", 1)
    tiff += struct.pack("<HHII", 0x9003, 2, len(dt_bytes), 56)
    tiff += struct.pack("<I", 0)
    tiff += dt_bytes  # 56..76
    # GPSIFD (at 76)
    tiff += struct.pack("<H", 4)
    tiff += struct.pack("<HHI", 0x0001, 2, 2) + b"N\x00\x00\x00"
    tiff += struct.pack("<HHII", 0x0002, 5, 3, 130)
    tiff += struct.pack("<HHI", 0x0003, 2, 2) + b"E\x00\x00\x00"
    tiff += struct.pack("<HHII", 0x0004, 5, 3, 154)
    tiff += struct.pack("<I", 0)
    # Lat: 15 deg 28 min 0 sec, Lon: 78 deg 28 min 0 sec
    tiff += struct.pack("<IIIIII", 15, 1, 28, 1, 0, 1)
    tiff += struct.pack("<IIIIII", 78, 1, 28, 1, 0, 1)

    app1_payload = b"Exif\x00\x00" + bytes(tiff)
    app1_seg = b"\xff\xe1" + struct.pack(">H", len(app1_payload) + 2) + app1_payload
    return b"\xff\xd8" + app1_seg + b"\xff\xd9"


def test_faculty_gps_photo_upload_validation_exif_and_rbac():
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
        _memory_buckets.clear()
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
            registration_number="24091A0501",
            name="Other Team Student",
            date_of_birth=date(2005, 5, 10),
            password_hash=hash_secret("10/05/2005"),
            gender="Male",
            section="A2",
            year="III Year",
        )
        s4 = Student(
            registration_number="24091A0502",
            name="Other Team Member",
            date_of_birth=date(2005, 6, 10),
            password_hash=hash_secret("10/06/2005"),
            gender="Female",
            section="A2",
            year="III Year",
        )
        fac1 = Faculty(
            faculty_code="FAC501",
            original_serial_number=1,
            name="Dr. Visit Guide",
            designation="Professor",
            department="CSE",
            status="Active",
            max_teams=5,
        )
        fac2 = Faculty(
            faculty_code="FAC502",
            original_serial_number=2,
            name="Dr. Other Guide",
            designation="Professor",
            department="CSE",
            status="Active",
            max_teams=5,
        )
        db.add_all([s1, s2, s3, s4, fac1, fac2])
        db.flush()

        acc1 = FacultyAccount(
            faculty_id=fac1.id,
            faculty_name=fac1.name,
            username="visitguide@rgmcet.edu.in",
            password_hash=hash_secret("Pass@1234"),
            role="faculty",
            is_active=True,
            must_change_password=False,
        )
        acc2 = FacultyAccount(
            faculty_id=fac2.id,
            faculty_name=fac2.name,
            username="otherguide@rgmcet.edu.in",
            password_hash=hash_secret("Pass@1234"),
            role="faculty",
            is_active=True,
            must_change_password=False,
        )
        t1 = Team(
            team_number="25CSE001",
            group_name="Group A",
            team_size=2,
            leader_student_id=s1.id,
            is_locked=True,
            approval_status="APPROVED",
        )
        t2 = Team(
            team_number="24CSE001",
            group_name="Group A",
            team_size=2,
            leader_student_id=s3.id,
            is_locked=True,
            approval_status="APPROVED",
        )
        db.add_all([acc1, acc2, t1, t2])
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
                    gender="Male",
                    mobile_number="9876543210",
                    email="s1@example.com",
                    section="A1",
                    group_name="Group A",
                    github_url="https://github.com/s1",
                    linkedin_url="https://www.linkedin.com/in/s1",
                ),
                TeamMember(
                    team_id=t1.id,
                    student_id=s2.id,
                    is_leader=False,
                    member_order=2,
                    student_name=s2.name,
                    registration_number=s2.registration_number,
                    gender="Female",
                    mobile_number="9876543211",
                    email="s2@example.com",
                    section="A1",
                    group_name="Group A",
                    github_url="https://github.com/s2",
                    linkedin_url="https://www.linkedin.com/in/s2",
                ),
                TeamMember(
                    team_id=t2.id,
                    student_id=s3.id,
                    is_leader=True,
                    member_order=1,
                    student_name=s3.name,
                    registration_number=s3.registration_number,
                    gender="Male",
                    mobile_number="9876543212",
                    email="s3@example.com",
                    section="A2",
                    group_name="Group A",
                    github_url="https://github.com/s3",
                    linkedin_url="https://www.linkedin.com/in/s3",
                ),
                TeamMember(
                    team_id=t2.id,
                    student_id=s4.id,
                    is_leader=False,
                    member_order=2,
                    student_name=s4.name,
                    registration_number=s4.registration_number,
                    gender="Female",
                    mobile_number="9876543213",
                    email="s4@example.com",
                    section="A2",
                    group_name="Group A",
                    github_url="https://github.com/s4",
                    linkedin_url="https://www.linkedin.com/in/s4",
                ),
                FacultyTeamAllocation(team_id=t1.id, faculty_id=fac1.id, allocated_by="ADMIN"),
                FacultyTeamAllocation(team_id=t2.id, faculty_id=fac2.id, allocated_by="ADMIN"),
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
    jpeg_bytes = _build_minimal_jpeg_with_exif()
    with TestClient(app) as client:
        f1_hdrs = {
            "Authorization": f"Bearer {client.post('/api/auth/faculty/login', json={'username': 'visitguide@rgmcet.edu.in', 'password': 'Pass@1234'}).json()['access_token']}"
        }
        f2_hdrs = {
            "Authorization": f"Bearer {client.post('/api/auth/faculty/login', json={'username': 'otherguide@rgmcet.edu.in', 'password': 'Pass@1234'}).json()['access_token']}"
        }
        s1_hdrs = {
            "Authorization": f"Bearer {client.post('/api/auth/student/login', json={'registration_number': '25091A0501', 'password': '10/05/2006'}).json()['access_token']}"
        }
        s3_hdrs = {
            "Authorization": f"Bearer {client.post('/api/auth/student/login', json={'registration_number': '24091A0501', 'password': '10/05/2005'}).json()['access_token']}"
        }

        # 1. Executable / non-image rejected -> 415
        bad_file = client.post(
            "/api/faculty/visits",
            headers=f1_hdrs,
            data={"team_id": str(t1_id)},
            files={"photo": ("malware.exe", BytesIO(b"MZ\x90\x00\x03\x00\x00\x00\x04\x00\x00\x00"), "application/octet-stream")},
        )
        assert bad_file.status_code == 415

        # 2. Cross-faculty upload rejected -> 403
        cross_fac = client.post(
            "/api/faculty/visits",
            headers=f2_hdrs,
            data={"team_id": str(t1_id)},
            files={"photo": ("visit.jpg", BytesIO(jpeg_bytes), "image/jpeg")},
        )
        assert cross_fac.status_code == 403

        # 3. Faculty 1 uploads JPEG with EXIF + device GPS
        ok = client.post(
            "/api/faculty/visits",
            headers=f1_hdrs,
            data={
                "team_id": str(t1_id),
                "device_latitude": "15.4667000",
                "device_longitude": "78.4833000",
                "gps_status": "DEVICE_PROVIDED",
                "remarks": "Reviewed prototype in Lab 2",
            },
            files={"photo": ("visit.jpg", BytesIO(jpeg_bytes), "image/jpeg")},
        )
        assert ok.status_code == 201, ok.text
        v_data = ok.json()
        visit_id = v_data["id"]
        assert v_data["gps_status"] == "DEVICE_PROVIDED"
        assert abs(v_data["exif_latitude"] - 15.4666667) < 0.001
        assert abs(v_data["exif_longitude"] - 78.4666667) < 0.001
        assert v_data["exif_captured_at"] == "2026:12:27 14:30:00"

        # 4. Faculty statistics
        stats = client.get("/api/faculty/visits", headers=f1_hdrs)
        assert stats.status_code == 200
        assert stats.json()["total_assigned_teams"] == 1
        assert stats.json()["teams_with_visits"] == 1
        assert stats.json()["teams_without_visits"] == 0
        assert stats.json()["total_visit_records"] == 1

        # 5. Student in Team 1 can view visit & photo; Student in Team 2 gets 403 on Team 1 photo
        s1_visits = client.get("/api/student/my-team/visits", headers=s1_hdrs)
        assert s1_visits.status_code == 200 and len(s1_visits.json()) == 1
        assert (
            client.get(
                f"/api/student/my-team/visits/{visit_id}/photo", headers=s1_hdrs
            ).status_code
            == 200
        )
        assert (
            client.get(
                f"/api/student/my-team/visits/{visit_id}/photo", headers=s3_hdrs
            ).status_code
            == 403
        )
        assert (
            client.get(
                f"/api/faculty/visits/{visit_id}/photo", headers=f2_hdrs
            ).status_code
            == 403
        )
    app.dependency_overrides.clear()
    engine.dispose()
