from fastapi.testclient import TestClient

from app.main import app


def test_security_headers_and_removed_resend_webhook():
    client = TestClient(app)
    res = client.get("/api/health")
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "DENY"
    assert res.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert "geolocation=(self)" in (res.headers.get("Permissions-Policy") or "")

    # Obsolete Resend webhook endpoint was removed
    webhook_res = client.post("/api/webhooks/resend", json={})
    assert webhook_res.status_code in (404, 405)


def test_admin_upload_rejects_oversized_or_invalid_extension():
    from app.database import Base
    from app.dependencies import get_current_admin
    from app.models import Admin

    client = TestClient(app)

    class _DummyAdmin:
        id = 1
        username = "admin"

    app.dependency_overrides[get_current_admin] = lambda: _DummyAdmin()
    try:
        bad_ext = client.post(
            "/api/admin/teams/import",
            files={"file": ("evil.exe", b"MZ...", "application/octet-stream")},
        )
        assert bad_ext.status_code == 400

        oversized = client.post(
            "/api/admin/teams/import",
            files={
                "file": (
                    "huge.xlsx",
                    b"x" * (10 * 1024 * 1024 + 10),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert oversized.status_code == 413
    finally:
        app.dependency_overrides.pop(get_current_admin, None)
