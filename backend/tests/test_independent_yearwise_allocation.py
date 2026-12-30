"""Mandatory test suite covering all 8 independent year-wise faculty allocation & final acceptance cases."""
from datetime import date, datetime, timezone
from pathlib import Path
import sys
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database import Base
from app.models import (
    EmailLog,
    Faculty,
    FacultyAccount,
    FacultyTeamAllocation,
    PortalServerConfig,
    Student,
    Team,
    TeamMember,
)
from app.services.faculty_service import (
    _build_year_faculty_options,
    _invalidate_faculty_caches,
    decide_faculty_team_approval,
    final_accept_faculty_teams,
    select_student_faculty_guide,
)


@pytest.fixture()
def db_session(tmp_path):
    db_file = tmp_path / "test_yearwise.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    session = Session()
    session.add(
        PortalServerConfig(
            id=1,
            portal_status="RUNNING",
            faculty_selection_status="RUNNING",
        )
    )
    session.commit()
    _invalidate_faculty_caches()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()
        _invalidate_faculty_caches()


def _make_faculty(db, *, code="FAC100", serial=1, name="Dr. Test", email="fac100@rgmcet.edu.in", ii_cap=12, iii_cap=12, eligible=True):
    fac = Faculty(
        faculty_code=code,
        original_serial_number=serial,
        name=name,
        department="CSE",
        designation="Assoc. Professor",
        email=email,
        status="Active",
        ii_year_capacity=ii_cap,
        iii_year_capacity=iii_cap,
        is_eligible_for_selection=eligible,
    )
    db.add(fac)
    db.flush()
    acc = FacultyAccount(
        faculty_id=fac.id,
        faculty_name=fac.name,
        username=email,
        password_hash="x",
        role="faculty",
        is_active=True,
        must_change_password=False,
    )
    db.add(acc)
    db.commit()
    db.refresh(fac)
    db.refresh(acc)
    return fac, acc


def _make_team(db, *, team_number: str, size: int, year_label: str, approval_status: str = "PENDING", faculty: Faculty | None = None, is_final: bool = False):
    semester = "II-II" if year_label == "II Year" else "III-II"
    students = []
    for i in range(1, size + 1):
        reg = f"{team_number}M{i}"
        s = Student(
            name=f"Student {reg}",
            registration_number=reg,
            date_of_birth=date(2005, 1, 1),
            password_hash="x",
            gender="Male" if i % 2 else "Female",
            section="A1",
            group_name="A",
            year=year_label,
            semester=semester,
            branch="CSE",
        )
        db.add(s)
        students.append(s)
    db.flush()
    now = datetime.now(timezone.utc)
    team = Team(
        team_number=team_number,
        group_name="Group A",
        team_size=size,
        leader_student_id=students[0].id,
        approval_status=approval_status,
        is_final_accepted=is_final,
        final_accepted_at=now if is_final else None,
        final_accepted_by=faculty.id if (is_final and faculty) else None,
    )
    db.add(team)
    db.flush()
    for i, s in enumerate(students, 1):
        db.add(
            TeamMember(
                team_id=team.id,
                student_id=s.id,
                is_leader=(i == 1),
                member_order=i,
                student_name=s.name,
                registration_number=s.registration_number,
                gender=s.gender,
                mobile_number=f"90{abs(hash(s.registration_number)) % 100000000:08d}",
                email=f"{s.registration_number.lower()}@rgmcet.edu.in",
                section="A1",
                group_name="Group A",
                github_url=f"https://github.com/{s.registration_number.lower()}",
                linkedin_url=f"https://linkedin.com/in/{s.registration_number.lower()}",
            )
        )
    if faculty is not None:
        db.add(FacultyTeamAllocation(faculty_id=faculty.id, team_id=team.id, allocated_by="test"))
    db.commit()
    db.refresh(team)
    return team, students[0]


def test_case_1_ii_finalized_iii_open_with_3_slots(db_session):
    fac, acc = _make_faculty(db_session, ii_cap=12, iii_cap=12)
    # II Year: 4 approved teams = 12/12
    for tn, sz in [("25CSE001", 3), ("25CSE002", 2), ("25CSE003", 4), ("25CSE004", 3)]:
        _make_team(db_session, team_number=tn, size=sz, year_label="II Year", approval_status="APPROVED", faculty=fac)
    # III Year: 3 approved teams = 9/12 (3 remaining)
    for tn, sz in [("24CSE001", 3), ("24CSE002", 3), ("24CSE003", 3)]:
        _make_team(db_session, team_number=tn, size=sz, year_label="III Year", approval_status="APPROVED", faculty=fac)

    with patch("app.services.email_service._trigger_background_email_queue"):
        res = final_accept_faculty_teams(db_session, acc, academic_year="Second Year")
    assert res.final_accepted_teams_count == 4

    db_session.refresh(fac)
    assert fac.is_eligible_for_selection is True
    assert fac.final_accepted_at is None

    # II Year finalized -> NOT available for II Year
    assert _build_year_faculty_options(db_session, "II Year", 3) == []
    # III Year has 3 remaining -> available for 2P and 3P, NOT 4P (Test Case 4!)
    assert [f.id for f in _build_year_faculty_options(db_session, "III Year", 2)] == [fac.id]
    assert [f.id for f in _build_year_faculty_options(db_session, "III Year", 3)] == [fac.id]
    assert _build_year_faculty_options(db_session, "III Year", 4) == []


def test_case_2_iii_finalized_ii_open(db_session):
    fac, acc = _make_faculty(db_session, ii_cap=10, iii_cap=11)
    for tn, sz in [("24CSE010", 2), ("24CSE011", 3), ("24CSE012", 3), ("24CSE013", 3)]:
        _make_team(db_session, team_number=tn, size=sz, year_label="III Year", approval_status="APPROVED", faculty=fac)
    for tn, sz in [("25CSE010", 2), ("25CSE011", 2), ("25CSE012", 3)]:
        _make_team(db_session, team_number=tn, size=sz, year_label="II Year", approval_status="APPROVED", faculty=fac)

    with patch("app.services.email_service._trigger_background_email_queue"):
        final_accept_faculty_teams(db_session, acc, academic_year="Third Year")

    db_session.refresh(fac)
    assert fac.is_eligible_for_selection is True
    assert _build_year_faculty_options(db_session, "III Year", 2) == []
    assert [f.id for f in _build_year_faculty_options(db_session, "II Year", 3)] == [fac.id]
    assert _build_year_faculty_options(db_session, "II Year", 4) == []


def test_case_3_and_8_both_years_finalized_and_separate_emails(db_session):
    fac, acc = _make_faculty(db_session, ii_cap=6, iii_cap=6)
    for tn, sz in [("25CSE020", 3), ("25CSE021", 3)]:
        _make_team(db_session, team_number=tn, size=sz, year_label="II Year", approval_status="APPROVED", faculty=fac)
    for tn, sz in [("24CSE020", 3), ("24CSE021", 3)]:
        _make_team(db_session, team_number=tn, size=sz, year_label="III Year", approval_status="APPROVED", faculty=fac)

    with patch("app.services.email_service._trigger_background_email_queue"):
        r2 = final_accept_faculty_teams(db_session, acc, academic_year="Second Year")
    ii_emails = db_session.query(EmailLog).count()
    assert r2.emails_queued == ii_emails and ii_emails > 0

    with patch("app.services.email_service._trigger_background_email_queue"):
        r3 = final_accept_faculty_teams(db_session, acc, academic_year="Third Year")
    total_emails = db_session.query(EmailLog).count()
    # Only Third Year emails added (6 students + 1 faculty = 7), zero duplicates for Second Year
    assert total_emails - ii_emails == r3.emails_queued == 7

    db_session.refresh(fac)
    assert fac.is_eligible_for_selection is False
    assert fac.final_accepted_at is not None
    assert _build_year_faculty_options(db_session, "II Year", 2) == []
    assert _build_year_faculty_options(db_session, "III Year", 2) == []


def test_case_5_reject_releases_only_that_year_capacity(db_session):
    fac, acc = _make_faculty(db_session, ii_cap=6, iii_cap=6)
    _make_team(db_session, team_number="25CSE030", size=3, year_label="II Year", approval_status="APPROVED", faculty=fac)
    _make_team(db_session, team_number="25CSE031", size=3, year_label="II Year", approval_status="APPROVED", faculty=fac)
    _make_team(db_session, team_number="24CSE030", size=3, year_label="III Year", approval_status="APPROVED", faculty=fac)
    t_rej, _ = _make_team(db_session, team_number="24CSE031", size=3, year_label="III Year", approval_status="PENDING", faculty=fac)

    assert _build_year_faculty_options(db_session, "III Year", 3) == []
    decide_faculty_team_approval(db_session, acc, t_rej.id, approve=False, rejection_reason="Team topic mismatch")

    # III Year now has 3 free slots; II Year remains full (0 free slots)
    assert [f.id for f in _build_year_faculty_options(db_session, "III Year", 3)] == [fac.id]
    assert _build_year_faculty_options(db_session, "II Year", 2) == []


def test_case_6_admin_block_hides_both_years(db_session):
    fac, _acc = _make_faculty(db_session, ii_cap=12, iii_cap=12, eligible=False)
    assert _build_year_faculty_options(db_session, "II Year", 2) == []
    assert _build_year_faculty_options(db_session, "III Year", 2) == []


def test_case_7_over_allocation_rejected_with_409(db_session):
    fac, _acc = _make_faculty(db_session, ii_cap=6, iii_cap=6)
    _make_team(db_session, team_number="24CSE040", size=3, year_label="III Year", approval_status="APPROVED", faculty=fac)
    _, leader_ok = _make_team(db_session, team_number="24CSE041", size=3, year_label="III Year")
    _, leader_overflow = _make_team(db_session, team_number="24CSE042", size=3, year_label="III Year")

    # First 3-member team takes the final 3 slots
    select_student_faculty_guide(db_session, leader_ok, fac.id, meeting_confirmed=True)

    # Second 3-member team must be rejected with HTTP 409
    with pytest.raises(HTTPException) as exc_info:
        select_student_faculty_guide(db_session, leader_overflow, fac.id, meeting_confirmed=True)
    assert exc_info.value.status_code == 409
    assert "0 remaining" in exc_info.value.detail
