import pytest

from app.config import Settings


def test_postgresql_scheme_normalized_to_pg8000():
    s = Settings(
        DATABASE_URL="postgresql://user:secret@db.railway.internal:5432/railway",
        ENVIRONMENT="production",
    )
    url = s.sqlalchemy_database_url
    assert url.drivername == "postgresql+pg8000"
    assert url.host == "db.railway.internal"
    assert url.database == "railway"


def test_postgres_scheme_normalized_to_pg8000():
    s = Settings(
        DATABASE_URL="postgres://user:secret@db.railway.internal:5432/railway?sslmode=require",
        ENVIRONMENT="production",
    )
    url = s.sqlalchemy_database_url
    assert url.drivername == "postgresql+pg8000"
    assert url.host == "db.railway.internal"
    assert url.database == "railway"
    assert "sslmode" not in url.query


def test_pg8000_scheme_preserved():
    s = Settings(
        DATABASE_URL="postgresql+pg8000://user:secret@db.railway.internal:5432/railway",
        ENVIRONMENT="production",
    )
    url = s.sqlalchemy_database_url
    assert url.drivername == "postgresql+pg8000"
    assert url.host == "db.railway.internal"
    assert url.database == "railway"


@pytest.mark.parametrize(
    "bad_url",
    [
        "ostgresql://user:secret@db.railway.internal:5432/railway",
        "mysql://user:secret@db.railway.internal:3306/railway",
        "http://db.railway.internal/railway",
    ],
)
def test_invalid_database_url_scheme_rejected_without_leaking_secret(bad_url: str):
    s = Settings(DATABASE_URL=bad_url, ENVIRONMENT="production")
    with pytest.raises(RuntimeError) as exc_info:
        _ = s.sqlalchemy_database_url
    msg = str(exc_info.value)
    assert "Invalid DATABASE_URL scheme" in msg
    assert "secret" not in msg
