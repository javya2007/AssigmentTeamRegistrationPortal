from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import Student, Team, TeamMember
from app.security import hash_secret
from app.services.ii_ii_import_service import (
    _load_nominal_rows,
    _load_team_groups,
    run_ii_ii_import,
)


def test_ii_ii_import_idempotent_and_preserves_dob():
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

    nominal_rows = _load_nominal_rows(
        __import__("pathlib").Path(__file__).resolve().parents[1]
        / "data"
        / "II_II Nominal list.xlsx"
    )
    team_groups = _load_team_groups(
        __import__("pathlib").Path(__file__).resolve().parents[1]
        / "data"
        / "II-II Complete_Team_Details (1).xlsx"
    )
    assert len(nominal_rows) == 419
    assert len(team_groups) == 137

    dob_sample = date(2006, 8, 15)
    pw_hash = hash_secret("15/08/2006")

    with TestingSessionLocal() as db:
        for row in nominal_rows:
            db.add(
                Student(
                    registration_number=row["registration_number"],
                    name=row["name"],
                    date_of_birth=dob_sample,
                    password_hash=pw_hash,
                    gender=row["gender"],
                    section=row["section"],
                    year="III Year",
                )
            )
        db.commit()

        # First run
        res1 = run_ii_ii_import(db)
        assert res1["nominal_count"] == 419
        assert res1["students_updated"] == 419
        assert res1["teams_inserted"] == 137
        assert res1["members_inserted"] == 374
        assert res1["size_counts"] == {2: 49, 3: 76, 4: 12}

        # Second run (idempotent — zero duplicates)
        res2 = run_ii_ii_import(db)
        assert res2["teams_inserted"] == 0
        assert res2["members_inserted"] == 0
        assert res2["teams_skipped"] == 137

        assert db.query(Student).count() == 419
        assert db.query(Team).count() == 137
        assert db.query(TeamMember).count() == 374
        assert db.query(Student).filter(Student.year == "II Year").count() == 419

    # Verify student login & existing team detection via API
    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        first_team_num = next(iter(team_groups.keys()))
        first_member_reg = team_groups[first_team_num][0]["registration_number"]
        login_resp = client.post(
            "/api/auth/student/login",
            json={"registration_number": first_member_reg, "password": "15/08/2006"},
        )
        assert login_resp.status_code == 200, login_resp.text
        headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}
        my_team = client.get("/api/student/my-team", headers=headers)
        assert my_team.status_code == 200, my_team.text
        assert my_team.json()["registered"] is True
        assert my_team.json()["team"]["team_number"] == first_team_num
    app.dependency_overrides.clear()
    engine.dispose()
