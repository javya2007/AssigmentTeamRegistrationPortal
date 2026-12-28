from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import Settings
from app.database import Base, get_db
from app.main import app
from app.seed import ensure_seed_data


def test_faculty_portal_railway_origin_cors_preflight_and_status(monkeypatch):
    origin = "https://assignment-link-faculty-portal.up.railway.app"
    s = Settings(ENVIRONMENT="production")
    assert origin in s.cors_origins_list
    assert "*" not in s.cors_origins_list

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    TestingSessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    Base.metadata.create_all(bind=engine)
    with TestingSessionLocal() as db:
        ensure_seed_data(db)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setattr("app.main.settings.ENVIRONMENT", "production")
    for mw in app.user_middleware:
        if mw.cls.__name__ == "ProductionCORSMiddleware":
            if origin not in mw.kwargs.get("allow_origins", []):
                mw.kwargs["allow_origins"].append(origin)
    app.middleware_stack = app.build_middleware_stack()
    app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(app) as client:
            for path in ("/api/portal/status", "/api/student/my-team/status", "/api/admin/server/status"):
                opt = client.options(
                    path,
                    headers={
                        "Origin": origin,
                        "Access-Control-Request-Method": "GET",
                        "Access-Control-Request-Headers": "authorization,content-type",
                    },
                )
                assert opt.status_code == 204
                assert opt.headers.get("access-control-allow-origin") == origin
                assert opt.headers.get("access-control-allow-credentials") == "true"

            get_res = client.get("/api/portal/status", headers={"Origin": origin})
            assert get_res.status_code == 200
            assert get_res.headers.get("access-control-allow-origin") == origin
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
