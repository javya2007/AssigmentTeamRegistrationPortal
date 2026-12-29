from datetime import date, datetime, timedelta, timezone
import base64
import hashlib
import hmac
import json
import os
import time

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models import EmailLog, EmailWebhookEvent, Faculty, Student, Team, TeamMember
from app.services.email_service import (
    enqueue_team_approval_emails,
    process_pending_email_queue,
    process_resend_webhook_event,
    recover_stale_email_jobs,
    verify_resend_webhook_signature,
)
import app.services.email_service as email_svc


@pytest.fixture()
def db_session(monkeypatch):
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    monkeypatch.setattr(email_svc, "SessionLocal", TestingSession)
    db = TestingSession()
    try:
        yield db
    finally:
        db.close()


def _seed_team(db, team_number="24CSE001", count=3):
    students = []
    for idx in range(1, count + 1):
        s = Student(
            registration_number=f"24091A05{idx:02d}",
            name=f"Student {idx}",
            date_of_birth=date(2005, 1, 1),
            password_hash="test-hash",
            email=f"student{idx}@rgmcet.edu.in",
            mobile_number=f"98765432{idx:02d}",
            section="A1",
            gender="Male",
            year="III Year",
        )
        db.add(s)
        students.append(s)
    db.flush()

    team = Team(
        team_number=team_number,
        group_name="Group A",
        team_size=count,
        leader_student_id=students[0].id,
        approval_status="APPROVED",
        allocation_version=1,
    )
    db.add(team)
    db.flush()

    for idx, s in enumerate(students, start=1):
        db.add(
            TeamMember(
                team_id=team.id,
                student_id=s.id,
                member_order=idx,
                is_leader=(idx == 1),
                student_name=s.name,
                registration_number=s.registration_number,
                email=s.email,
                mobile_number=s.mobile_number,
                section=s.section,
                gender=s.gender,
                group_name="Group A",
                github_url=f"https://github.com/student{idx}",
                linkedin_url=f"https://www.linkedin.com/in/student{idx}",
            )
        )
    db.commit()
    db.refresh(team)
    return team


def test_approval_and_rejection_templates_and_idempotency(db_session):
    team = _seed_team(db_session, "24CSE001", count=3)

    # Enqueue approval emails
    logs_first = enqueue_team_approval_emails(
        db_session, team, "Dr. B. Bhaskara Rao", "APPROVED"
    )
    assert len(logs_first) == 3

    # Duplicate call for same allocation_version must not create duplicate rows
    logs_second = enqueue_team_approval_emails(
        db_session, team, "Dr. B. Bhaskara Rao", "APPROVED"
    )
    assert len(logs_second) == 3
    assert db_session.query(EmailLog).count() == 3

    # Verify personalized HTML & plain-text payload
    for idx, log in enumerate(logs_first, start=1):
        payload = json.loads(log.payload_json)
        assert "Congratulations! Your Team Has Been Approved" in payload["subject"]
        assert f"Dear Student {idx}," in payload["text"]
        assert "APPROVAL STATUS: APPROVED" in payload["text"]
        assert f"Registration ID: 24091A05{idx:02d}" in payload["text"]
        assert "RGMCET" in payload["text"]
        assert "<strong style='color:#047857'>APPROVED</strong>" in payload["html"]

    # New allocation version + rejection creates separate TEAM_REJECTED logs
    team.allocation_version = 2
    db_session.commit()
    rej_logs = enqueue_team_approval_emails(
        db_session, team, "Dr. B. Bhaskara Rao", "REJECTED", "Problem statement unclear"
    )
    assert len(rej_logs) == 3
    assert db_session.query(EmailLog).count() == 6
    rej_payload = json.loads(rej_logs[0].payload_json)
    assert "Update on Your Team Registration" in rej_payload["subject"]
    assert "REGISTRATION STATUS: REJECTED" in rej_payload["text"]
    assert "Problem statement unclear" in rej_payload["text"]


def test_queue_retries_backoff_and_restart_recovery(db_session):
    team = _seed_team(db_session, "24CSE002", count=2)
    enqueue_team_approval_emails(db_session, team, "Dr. K. Narsimulu", "APPROVED")

    # Simulate first send failing once (should requeue with next_retry_at) and second succeeding
    calls = []

    def flaky_send(msg):
        calls.append(msg["To"])
        if msg["To"] == "student1@rgmcet.edu.in":
            raise RuntimeError("Resend API HTTP 429: rate limited")

    res = process_pending_email_queue(batch_size=10, send_fn=flaky_send)
    assert res["processed"] == 2
    assert res["sent"] == 1
    assert res["requeued"] == 1

    row1 = db_session.query(EmailLog).filter_by(recipient_email="student1@rgmcet.edu.in").first()
    assert row1.status == "PENDING"
    assert row1.attempts == 1
    assert row1.next_retry_at is not None

    # Simulate stale SENDING job left by a crash/restart
    row1.status = "SENDING"
    row1.updated_at = datetime.now(timezone.utc) - timedelta(minutes=10)
    db_session.commit()

    recovered = recover_stale_email_jobs()
    assert recovered == 1
    db_session.refresh(row1)
    assert row1.status == "PENDING"

    # Now retry succeeds
    res2 = process_pending_email_queue(batch_size=10, send_fn=lambda _msg: None)
    assert res2["sent"] == 1
    db_session.refresh(row1)
    assert row1.status == "SENT"


def test_webhook_signature_events_idempotency_and_out_of_order(db_session, monkeypatch):
    team = _seed_team(db_session, "24CSE003", count=2)
    log = enqueue_team_approval_emails(db_session, team, "Dr. K. Narsimulu", "APPROVED")[0]
    log.provider_message_id = "re_msg_12345"
    log.status = "SENT"
    db_session.commit()

    raw_secret = base64.b64encode(b"test-webhook-secret-32-bytes-key!").decode("ascii")
    monkeypatch.setenv("RESEND_WEBHOOK_SECRET", f"whsec_{raw_secret}")

    body = json.dumps({
        "type": "email.delivered",
        "created_at": "2026-12-29T01:00:00Z",
        "data": {"email_id": "re_msg_12345"},
    }).encode("utf-8")
    ts = str(int(time.time()))
    svix_id = "msg_evt_001"
    signed = f"{svix_id}.{ts}.{body.decode('utf-8')}".encode("utf-8")
    sig = base64.b64encode(
        hmac.new(base64.b64decode(raw_secret), signed, hashlib.sha256).digest()
    ).decode("ascii")

    ok, err = verify_resend_webhook_signature(
        body, {"svix-id": svix_id, "svix-timestamp": ts, "svix-signature": f"v1,{sig}"}
    )
    assert ok is True and err is None

    # Process email.delivered
    out1 = process_resend_webhook_event(db_session, json.loads(body), svix_id=svix_id)
    assert out1["status"] == "DELIVERED"

    # Duplicate svix-id must be ignored
    dup = process_resend_webhook_event(db_session, json.loads(body), svix_id=svix_id)
    assert dup.get("duplicate") is True
    assert db_session.query(EmailWebhookEvent).count() == 1

    # Out-of-order email.sent must NOT downgrade DELIVERED back to SENT
    out_of_order = process_resend_webhook_event(
        db_session,
        {"type": "email.sent", "created_at": "2026-12-29T00:59:50Z", "data": {"email_id": "re_msg_12345"}},
        svix_id="msg_evt_002",
    )
    assert out_of_order["status"] == "DELIVERED"

    # email.failed transitions status to FAILED
    failed_evt = process_resend_webhook_event(
        db_session,
        {
            "type": "email.failed",
            "created_at": "2026-12-29T01:01:00Z",
            "data": {"email_id": "re_msg_12345", "failed": {"reason": "Domain suppressed"}},
        },
        svix_id="msg_evt_003",
    )
    assert failed_evt["status"] == "FAILED"
    db_session.refresh(log)
    assert "Domain suppressed" in log.error_message


def test_bulk_890_students_enqueue_and_dispatch(db_session):
    # 297 teams * 3 members = 891 students
    sent_recipients = []
    for t_idx in range(1, 298):
        students = []
        for m_idx in range(1, 4):
            reg = f"25091A{t_idx:03d}{m_idx}"
            s = Student(
                registration_number=reg,
                name=f"Student {reg}",
                date_of_birth=date(2006, 1, 1),
                password_hash="test-hash",
                email=f"{reg.lower()}@rgmcet.edu.in",
            )
            db_session.add(s)
            students.append(s)
        db_session.flush()
        team = Team(
            team_number=f"25CSE{t_idx:03d}",
            group_name="Group A",
            team_size=3,
            leader_student_id=students[0].id,
            approval_status="APPROVED",
            allocation_version=1,
        )
        db_session.add(team)
        db_session.flush()
        for m_idx, s in enumerate(students, start=1):
            db_session.add(
                TeamMember(
                    team_id=team.id,
                    student_id=s.id,
                    member_order=m_idx,
                    is_leader=(m_idx == 1),
                    student_name=s.name,
                    registration_number=s.registration_number,
                    email=s.email,
                    gender="Male",
                    mobile_number=f"9{t_idx:03d}{m_idx:06d}",
                    section="A1",
                    group_name="Group A",
                    github_url=f"https://github.com/{s.registration_number.lower()}",
                    linkedin_url=f"https://www.linkedin.com/in/{s.registration_number.lower()}",
                )
            )
    db_session.commit()

    teams = db_session.query(Team).all()
    for team in teams:
        enqueue_team_approval_emails(db_session, team, "Dr. B. Bhaskara Rao", "APPROVED")

    assert db_session.query(EmailLog).count() == 891

    while True:
        batch = process_pending_email_queue(
            batch_size=150, send_fn=lambda msg: sent_recipients.append(msg["To"])
        )
        if batch["processed"] == 0:
            break

    assert len(sent_recipients) == 891
    assert len(set(sent_recipients)) == 891


def test_gmail_api_oauth_refresh_and_send(db_session, monkeypatch):
    monkeypatch.setenv("EMAIL_PROVIDER", "gmail_api")
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test-client-id.apps.googleusercontent.com")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "test-client-secret")
    monkeypatch.setenv("GOOGLE_REFRESH_TOKEN", "1//test-refresh-token")
    monkeypatch.setenv("EMAIL_FROM", "24091a0511@rgmcet.edu.in")
    monkeypatch.setenv("EMAIL_FROM_NAME", "Assignment Team Registration Portal")
    monkeypatch.setenv("EMAIL_REPLY_TO", "24091a0511@rgmcet.edu.in")

    # Reset in-memory token cache
    email_svc._gmail_token_cache.update({"access_token": None, "expires_at": 0.0, "client_id": None})

    cfg = email_svc.get_effective_email_config(db_session)
    assert cfg["active_provider"] == "GMAIL_API"
    assert cfg["gmail_configured"] is True
    assert cfg["from_email"] == "24091a0511@rgmcet.edu.in"
    assert cfg["sender_error"] is None

    calls = []

    class FakeResp:
        def __init__(self, status_code, payload, headers=None):
            self.status_code = status_code
            self._payload = payload
            self.text = json.dumps(payload)
            self.headers = headers or {}

        def json(self):
            return self._payload

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, **kwargs):
            calls.append((url, kwargs))
            if "oauth2.googleapis.com/token" in url:
                return FakeResp(200, {"access_token": "ya29.test-access-token", "expires_in": 3600})
            if "gmail.googleapis.com/gmail/v1/users/me/messages/send" in url:
                assert kwargs["headers"]["Authorization"] == "Bearer ya29.test-access-token"
                assert "raw" in kwargs["json"]
                return FakeResp(200, {"id": "18f0abc123gmail"})
            raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(email_svc.httpx, "Client", FakeClient)

    verify_res = email_svc.verify_resend_configuration(db_session, check_connectivity=True)
    assert verify_res["ok"] is True
    assert "Gmail REST API" in verify_res["message"]

    test_res = email_svc.send_resend_test_email(
        db_session, recipient_email="24091a0511@rgmcet.edu.in"
    )
    assert test_res["ok"] is True
    assert test_res["test_email_sent"] is True
    assert test_res["provider_message_id"] == "18f0abc123gmail"


def test_gmail_oauth_errors_never_return_portal_401():
    from app.routers.admin import _classify_email_provider_error

    assert _classify_email_provider_error(
        "Google OAuth token refresh failed (HTTP 401 unauthorized_client): Unauthorized"
    ) == (502, "GMAIL_AUTH_FAILED")
    assert _classify_email_provider_error(
        "Google OAuth refresh token expired or revoked (invalid_grant)."
    ) == (502, "GMAIL_REFRESH_TOKEN_EXPIRED")
    assert _classify_email_provider_error(
        "Gmail API OAuth configuration incomplete: set GOOGLE_CLIENT_ID."
    ) == (400, "EMAIL_PROVIDER_UNCONFIGURED")
    assert _classify_email_provider_error(
        "Gmail API sending quota exceeded."
    ) == (429, "GMAIL_QUOTA_EXCEEDED")
    assert _classify_email_provider_error(
        "Gmail API request timed out."
    ) == (504, "EMAIL_PROVIDER_TIMEOUT")



