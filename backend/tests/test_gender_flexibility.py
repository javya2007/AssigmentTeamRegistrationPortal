from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models import PortalServerConfig, Student, TeamCounter
from app.schemas import TeamMemberInput, TeamSubmitRequest
from app.services.team_service import add_member_to_existing_team, submit_team


@pytest.fixture()
def db_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    db = TestingSession()
    db.add(PortalServerConfig(id=1, portal_status="RUNNING", faculty_selection_status="RUNNING"))
    db.add(TeamCounter(group_name="Group A", prefix="24CSE", last_number=0))
    db.add(TeamCounter(group_name="Group B", prefix="25CSE", last_number=0))
    db.commit()
    try:
        yield db
    finally:
        db.close()


def _make_students(db, prefix, genders):
    created = []
    letters = ["Alpha", "Beta", "Gamma", "Delta"]
    for idx, gender in enumerate(genders, start=1):
        reg = f"{prefix}{idx:02d}"
        s = Student(
            registration_number=reg,
            name=f"Student {letters[idx - 1]}",
            date_of_birth=date(2005, 1, 1),
            password_hash="test-hash",
            gender=gender,
            section="A1",
            group_name="A",
            email=f"{reg.lower()}@rgmcet.edu.in",
            mobile_number=f"9{abs(hash(reg)) % 10**9:09d}",
            year="III Year",
        )
        db.add(s)
        created.append(s)
    db.commit()
    return created


def _member_input(s):
    return TeamMemberInput(
        student_name=s.name,
        registration_number=s.registration_number,
        gender=s.gender,
        mobile_number=s.mobile_number,
        email=s.email,
        section=s.section,
        github_url=f"https://github.com/{s.registration_number.lower()}",
        linkedin_url=f"https://www.linkedin.com/in/{s.registration_number.lower()}",
    )


def test_all_male_all_female_and_mixed_teams_allowed(db_session):
    # 2P All-Male + add 3rd Male member
    males = _make_students(db_session, "24091A05", ["Male", "Male", "Male"])
    t_male = submit_team(
        db_session,
        males[0],
        TeamSubmitRequest(team_size=2, terms_accepted=True, members=[_member_input(males[0]), _member_input(males[1])]),
    )
    assert t_male.team_size == 2
    updated = add_member_to_existing_team(db_session, males[0], _member_input(males[2]))
    assert updated.team_size == 3

    # 4P All-Female
    females = _make_students(db_session, "25091A05", ["Female", "Female", "Female", "Female"])
    t_female = submit_team(
        db_session,
        females[0],
        TeamSubmitRequest(team_size=4, terms_accepted=True, members=[_member_input(s) for s in females]),
    )
    assert t_female.team_size == 4

    # 3P Mixed
    mixed = _make_students(db_session, "24091A06", ["Male", "Female", "Male"])
    t_mixed = submit_team(
        db_session,
        mixed[0],
        TeamSubmitRequest(team_size=3, terms_accepted=True, members=[_member_input(s) for s in mixed]),
    )
    assert t_mixed.team_size == 3
