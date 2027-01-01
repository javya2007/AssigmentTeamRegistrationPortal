"""Verify academic-year-based team number generation (25CSE for II-II, 24CSE for III-II)."""
from datetime import date
from pathlib import Path
import sys

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database import Base
from app.models import Student, Team, TeamCounter
from app.services.team_service import _allocate_next_team_number
from app.services.validation import resolve_student_batch_prefix


@pytest.fixture()
def db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'team_num.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    session = Session()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _student(reg, year, sem):
    return Student(
        registration_number=reg,
        name=f"Stu {reg}",
        date_of_birth=date(2006, 1, 1),
        password_hash="x",
        year=year,
        semester=sem,
        branch="CSE",
        section="A1",
        group_name="A",
    )


def test_resolve_student_batch_prefix():
    assert resolve_student_batch_prefix(_student("25091A0501", "II Year", "II-II")) == ("25CSE", "25CSE")
    assert resolve_student_batch_prefix(_student("24091A0501", "III Year", "III-II")) == ("24CSE", "24CSE")
    # Lateral entry III-Year student starting with 25095A MUST still get 24CSE
    assert resolve_student_batch_prefix(_student("25095A0542", "III Year", "III-II")) == ("24CSE", "24CSE")
    # Missing year/semester falls back safely on reg_no
    assert resolve_student_batch_prefix(_student("25091A0599", None, None)) == ("25CSE", "25CSE")
    assert resolve_student_batch_prefix(_student("24091A0599", None, None)) == ("24CSE", "24CSE")


def test_allocate_next_team_number_independent_prefixes_and_lag_recovery(db):
    s_ii = _student("25091A0510", "II Year", "II-II")
    s_iii = _student("24091A0510", "III Year", "III-II")
    s_lat = _student("25095A0542", "III Year", "III-II")
    db.add_all([s_ii, s_iii, s_lat])
    db.flush()

    # Pre-existing teams (no 25CSE counter row yet; 24CSE counter lags behind 24CSE186)
    db.add(Team(team_number="25CSE186", group_name="Group A", team_size=2, leader_student_id=s_ii.id))
    db.add(Team(team_number="24CSE186", group_name="Group A", team_size=2, leader_student_id=s_iii.id))
    db.add(TeamCounter(group_name="24CSE", prefix="24CSE", last_number=185))
    db.commit()

    # II-II student gets 25CSE187 (NOT 24CSE187!)
    assert _allocate_next_team_number(db, s_ii) == "25CSE187"
    # III-II student recovers past existing 24CSE186 and gets 24CSE187
    assert _allocate_next_team_number(db, s_iii) == "24CSE187"
    # Lateral-entry III-II student gets 24CSE188 (NOT 25CSE!)
    assert _allocate_next_team_number(db, s_lat) == "24CSE188"
    # Next II-II student gets 25CSE188
    assert _allocate_next_team_number(db, s_ii) == "25CSE188"
