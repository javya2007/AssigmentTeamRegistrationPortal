"""Resend-only HTTPS API email delivery, webhook tracking, and individual team notifications."""

from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formataddr, parseaddr
import hashlib
import hmac
import html
import json
import logging
import os
from pathlib import Path
import re
import socket
import ssl
import threading
import time
from typing import Callable

from dotenv import load_dotenv
import httpx
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from app.config import get_settings
from app.database import SessionLocal
from app.models import EmailLog, EmailWebhookEvent, SystemEmailSetting, Team, TeamMember

load_dotenv(Path(__file__).resolve().parents[2] / ".env")
load_dotenv()

logger = logging.getLogger(__name__)
settings = get_settings()

EMAIL_SUBJECT = "Assignment Team Members"
AUTO_EVENT_NOTIFICATION_TYPES = (
    "FACULTY_REQUEST_RECEIVED",
    "STUDENT_REQUEST_PENDING",
    "FACULTY_GUIDE_CHANGED",
    "REQUEST_WITHDRAWN",
    "FINAL_STUDENT_ACCEPTANCE",
    "FINAL_FACULTY_ALLOCATION",
    "FINAL_REJECTION",
    "TEAM_APPROVAL",
    "TITLE_REVIEW",
    "TEAM_INVITATION",
)
_EMAIL_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="email-worker")
RESEND_API_ENDPOINT = "https://api.resend.com/emails"
GOOGLE_OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"
GMAIL_API_SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
_gmail_token_lock = threading.Lock()
_gmail_token_cache: dict = {"access_token": None, "expires_at": 0.0, "client_id": None}
_bulk_queue_lock = threading.Lock()
_bulk_queue_running = False
_bulk_queue_all_types = False
_quota_pause_state: dict = {"paused": False, "reason": None, "paused_at": None}


def get_email_queue_state() -> dict:
    return {
        "running": _bulk_queue_running,
        "paused_due_to_quota": bool(_quota_pause_state.get("paused")),
        "quota_pause_reason": _quota_pause_state.get("reason"),
        "paused_at": _quota_pause_state.get("paused_at"),
    }


def pause_email_queue(reason: str = "Paused by administrator.") -> dict:
    _quota_pause_state["paused"] = True
    _quota_pause_state["reason"] = reason
    _quota_pause_state["paused_at"] = datetime.now(timezone.utc).isoformat()
    return get_email_queue_state()


def resume_email_queue() -> dict:
    _quota_pause_state["paused"] = False
    _quota_pause_state["reason"] = None
    _quota_pause_state["paused_at"] = None
    _trigger_background_email_queue()
    return get_email_queue_state()
VALID_EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
DISALLOWED_SENDER_DOMAINS = {"gmail.com", "googlemail.com"}
PLACEHOLDER_SENDER_DOMAINS = {
    "yourdomain.com",
    "yourdomain.edu",
    "example.com",
    "example.org",
    "example.net",
}


def _parse_sender_value(raw_from: str | None) -> tuple[str, str]:
    """Parse 'Display Name <addr@domain>' or 'addr@domain' into (name, lowercase_email)."""
    cleaned = (raw_from or "").strip()
    if not cleaned:
        return "", ""
    name, addr = parseaddr(cleaned)
    return name.strip(), addr.strip().lower()


def _extract_sender_domain(sender_email: str | None) -> str | None:
    addr = (sender_email or "").strip().lower()
    if "@" not in addr:
        return None
    return addr.rsplit("@", 1)[1].strip() or None


def validate_sender_email(
    sender_email: str | None, *, provider: str = "RESEND"
) -> tuple[bool, str | None]:
    """Validate that the sender address is valid for the active email provider."""
    addr = (sender_email or "").strip().lower()
    if not addr or not VALID_EMAIL_RE.match(addr):
        return (
            False,
            "Sender email (EMAIL_FROM) is not configured or invalid. "
            "Set EMAIL_FROM to an authorized sender email address (e.g. 24091a0511@rgmcet.edu.in).",
        )
    if (provider or "RESEND").upper() == "GMAIL_API":
        return True, None
    domain = addr.rsplit("@", 1)[1].lower()
    if domain in DISALLOWED_SENDER_DOMAINS:
        return (
            False,
            "Gmail addresses (@gmail.com) cannot be used as the Resend sender address. "
            "Set EMAIL_FROM to an address on your verified Resend domain, and keep your Gmail address in RESEND_REPLY_TO.",
        )
    if domain in PLACEHOLDER_SENDER_DOMAINS:
        return (
            False,
            f"Sender domain '{domain}' is a placeholder. "
            "Set EMAIL_FROM to an address on your verified Resend domain.",
        )
    return True, None


def _derive_encryption_key() -> bytes:
    secret = (
        (os.getenv("EMAIL_ENCRYPTION_KEY") or settings.EMAIL_ENCRYPTION_KEY or "").strip()
        or (os.getenv("JWT_SECRET_KEY") or settings.JWT_SECRET_KEY or "").strip()
        or "dev-only-change-in-production-secret-key"
    )
    return hashlib.sha256(f"email-secret:{secret}".encode("utf-8")).digest()


def encrypt_secret(plaintext: str | None) -> str | None:
    if not plaintext:
        return None
    key = _derive_encryption_key()
    nonce = os.urandom(16)
    data = plaintext.encode("utf-8")
    stream = bytearray()
    counter = 0
    while len(stream) < len(data):
        stream.extend(
            hashlib.sha256(key + nonce + counter.to_bytes(4, "big")).digest()
        )
        counter += 1
    cipher = bytes(b ^ s for b, s in zip(data, stream))
    tag = hmac.new(key, nonce + cipher, hashlib.sha256).digest()
    return "v1:" + base64.urlsafe_b64encode(nonce + tag + cipher).decode("ascii")


def decrypt_secret(token: str | None) -> str | None:
    if not token:
        return None
    if not token.startswith("v1:"):
        return token
    try:
        raw = base64.urlsafe_b64decode(token[3:].encode("ascii"))
        if len(raw) < 48:
            return None
        nonce, tag, cipher = raw[:16], raw[16:48], raw[48:]
        key = _derive_encryption_key()
        expected = hmac.new(key, nonce + cipher, hashlib.sha256).digest()
        if not hmac.compare_digest(tag, expected):
            return None
        stream = bytearray()
        counter = 0
        while len(stream) < len(cipher):
            stream.extend(
                hashlib.sha256(key + nonce + counter.to_bytes(4, "big")).digest()
            )
            counter += 1
        return bytes(b ^ s for b, s in zip(cipher, stream)).decode("utf-8")
    except Exception:
        return None


def _parse_bool_env(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    val = raw.strip().lower()
    if val in ("1", "true", "yes", "on"):
        return True
    if val in ("0", "false", "no", "off"):
        return False
    raise ValueError(f"Environment variable {name} must be true or false.")


def _get_or_create_system_settings(db: Session) -> SystemEmailSetting:
    row = db.query(SystemEmailSetting).filter(SystemEmailSetting.id == 1).first()
    if row is None:
        row = SystemEmailSetting(id=1)
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def get_effective_email_config(db: Session | None = None) -> dict:
    """Resolve effective Resend configuration (environment variables first, DB fallback)."""
    db_row: SystemEmailSetting | None = None
    if db is not None:
        try:
            db_row = (
                db.query(SystemEmailSetting)
                .filter(SystemEmailSetting.id == 1)
                .first()
            )
        except Exception:
            logger.exception("Failed to read system_settings row; rolling back session")
            try:
                db.rollback()
            except Exception:
                pass
            db_row = None

    raw_env_from = (
        os.getenv("EMAIL_FROM")
        or settings.EMAIL_FROM
        or os.getenv("RESEND_FROM")
        or settings.RESEND_FROM
        or os.getenv("RESEND_FROM_EMAIL")
        or settings.RESEND_FROM_EMAIL
        or ""
    ).strip()
    parsed_from_name, parsed_from_email = _parse_sender_value(raw_env_from)

    env_from_name = (
        os.getenv("EMAIL_FROM_NAME")
        or settings.EMAIL_FROM_NAME
        or os.getenv("RESEND_FROM_NAME")
        or settings.RESEND_FROM_NAME
        or "Assignment Team Registration Portal"
    ).strip()
    env_reply_to = (
        os.getenv("EMAIL_REPLY_TO")
        or settings.EMAIL_REPLY_TO
        or os.getenv("RESEND_REPLY_TO")
        or settings.RESEND_REPLY_TO
        or ""
    ).strip()
    env_resend_key = (os.getenv("RESEND_API_KEY") or settings.RESEND_API_KEY or "").strip()
    env_webhook_secret = (
        os.getenv("RESEND_WEBHOOK_SECRET") or settings.RESEND_WEBHOOK_SECRET or ""
    ).strip()

    env_provider = (
        os.getenv("EMAIL_PROVIDER") or settings.EMAIL_PROVIDER or "gmail_api"
    ).strip().lower()
    google_client_id = (
        os.getenv("GOOGLE_CLIENT_ID")
        or os.getenv("GMAIL_CLIENT_ID")
        or settings.GOOGLE_CLIENT_ID
        or ""
    ).strip()
    google_client_secret = (
        os.getenv("GOOGLE_CLIENT_SECRET")
        or os.getenv("GMAIL_CLIENT_SECRET")
        or settings.GOOGLE_CLIENT_SECRET
        or ""
    ).strip()
    google_refresh_token = (
        os.getenv("GOOGLE_REFRESH_TOKEN")
        or os.getenv("GMAIL_REFRESH_TOKEN")
        or settings.GOOGLE_REFRESH_TOKEN
        or ""
    ).strip()
    google_redirect_uri = (
        os.getenv("GOOGLE_REDIRECT_URI")
        or settings.GOOGLE_REDIRECT_URI
        or "https://developers.google.com/oauthplayground"
    ).strip()

    db_resend_key = decrypt_secret(db_row.resend_api_key_encrypted) if db_row else None
    resend_api_key = (env_resend_key or db_resend_key or "").strip()

    db_sender_email = (
        _parse_sender_value(db_row.sender_email)[1]
        if db_row and db_row.sender_email
        else ""
    )
    use_gmail = True
    active_provider = "GMAIL_API"

    from_email = (parsed_from_email or db_sender_email or "").strip().lower()
    from_name = (
        parsed_from_name
        or (db_row.sender_name if db_row and db_row.sender_name else "")
        or env_from_name
        or "Assignment Team Registration Portal"
    ).strip()
    reply_to = ""

    sender_valid, sender_error = validate_sender_email(
        from_email, provider=active_provider
    )
    gmail_configured = bool(
        google_client_id
        and google_client_secret
        and google_refresh_token
        and sender_valid
    )
    email_configured = gmail_configured
    if not gmail_configured and not sender_error:
        sender_error = (
            "Gmail API OAuth configuration incomplete: set GOOGLE_CLIENT_ID, "
            "GOOGLE_CLIENT_SECRET, GOOGLE_REFRESH_TOKEN, and EMAIL_FROM."
        )
    has_webhook_secret = bool(env_webhook_secret)

    timeout_raw = (
        os.getenv("EMAIL_TIMEOUT_SECONDS")
        or os.getenv("RESEND_TIMEOUT_SECONDS")
        or str(settings.EMAIL_TIMEOUT_SECONDS or 15)
    ).strip()
    try:
        timeout = max(5, int(timeout_raw))
    except ValueError:
        timeout = 15

    retries_raw = (
        os.getenv("EMAIL_MAX_RETRIES") or str(settings.EMAIL_MAX_RETRIES or 3)
    ).strip()
    try:
        max_retries = max(1, min(5, int(retries_raw)))
    except ValueError:
        max_retries = 3

    return {
        "from_email": from_email or None,
        "from_name": from_name,
        "reply_to": reply_to or None,
        "sender_error": sender_error,
        "active_provider": active_provider,
        "google_client_id": google_client_id,
        "google_client_secret": google_client_secret,
        "google_refresh_token": google_refresh_token,
        "google_redirect_uri": google_redirect_uri,
        "gmail_configured": gmail_configured,
        "resend_api_key": resend_api_key,
        "has_resend_api_key": bool(resend_api_key.startswith("re_")) or gmail_configured,
        "has_webhook_secret": has_webhook_secret,
        "primary_provider": active_provider,
        "fallback_provider": None,
        "email_configured": email_configured,
        "resend_configured": email_configured,
        "resend_status": "CONFIGURED" if email_configured else "UNCONFIGURED",
        "config_status": "ACTIVE" if email_configured else "UNCONFIGURED",
        "source": (
            "environment"
            if (env_resend_key or parsed_from_email or google_client_id)
            else (
                "database"
                if db_row and (db_row.sender_email or db_row.resend_api_key_encrypted)
                else "environment"
            )
        ),
        "updated_at": db_row.updated_at if db_row else None,
        "timeout": timeout,
        "max_retries": max_retries,
    }


def get_email_config_status(db: Session) -> dict:
    """Return masked Resend configuration status (never returns raw API keys or webhook secrets)."""
    cfg = get_effective_email_config(db)
    sender_domain = _extract_sender_domain(cfg["from_email"])
    domain_warning: str | None = None
    if cfg.get("sender_error"):
        domain_warning = cfg["sender_error"]
    elif cfg.get("active_provider") != "GMAIL_API" and sender_domain and db is not None:
        try:
            recent_403 = (
                db.query(EmailLog.error_message)
                .filter(
                    EmailLog.status == "FAILED",
                    EmailLog.error_message.ilike("%not verified in resend%"),
                )
                .order_by(EmailLog.updated_at.desc())
                .first()
            )
            if recent_403 and recent_403[0] and sender_domain in recent_403[0].lower():
                domain_warning = (
                    f"Your sending domain ({sender_domain}) is not verified in Resend. "
                    "Verify the domain and its DNS records before sending emails."
                )
        except Exception:
            try:
                db.rollback()
            except Exception:
                pass
    return {
        "sender_email": cfg["from_email"],
        "sender_name": cfg["from_name"],
        "sender_domain": sender_domain,
        "reply_to_email": cfg["reply_to"],
        "has_resend_api_key": cfg["has_resend_api_key"],
        "has_webhook_secret": cfg["has_webhook_secret"],
        "primary_provider": cfg.get("active_provider", "GMAIL_API"),
        "resend_status": cfg["resend_status"],
        "config_status": "DOMAIN_UNVERIFIED" if domain_warning else cfg["config_status"],
        "domain_verification_warning": domain_warning,
        "source": cfg["source"],
        "updated_at": cfg["updated_at"],
    }


def save_email_config(db: Session, payload) -> dict:
    """Persist Resend settings to system_settings with encrypted API key."""
    row = _get_or_create_system_settings(db)
    row.sender_email = (payload.sender_email or "").strip().lower() or None
    row.sender_name = (
        (payload.sender_name or "").strip() or "Assignment Team Registration Portal"
    )
    row.reply_to_email = (payload.reply_to_email or "").strip().lower() or None
    if payload.resend_api_key is not None and payload.resend_api_key.strip() != "":
        row.resend_api_key_encrypted = encrypt_secret(payload.resend_api_key.strip())
    db.flush()

    effective = get_effective_email_config(db)
    row.config_status = effective["config_status"]
    db.commit()
    db.refresh(row)
    return get_email_config_status(db)


def _probe_resend_connectivity(
    api_key: str, timeout: float = 8.0, sender_domain: str | None = None
) -> tuple[bool, str]:
    """Verify DNS, IPv4/TLS connectivity, API key, and sender domain verification on api.resend.com."""
    try:
        socket.getaddrinfo("api.resend.com", 443, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        return False, f"DNS resolution failed for api.resend.com: {exc}"

    http_timeout = httpx.Timeout(timeout, connect=min(5.0, timeout), read=timeout)
    last_err = "Unable to connect to https://api.resend.com"
    for use_ipv4 in (False, True):
        transport = httpx.HTTPTransport(local_address="0.0.0.0") if use_ipv4 else None
        try:
            with httpx.Client(timeout=http_timeout, transport=transport) as client:
                resp = client.get(
                    "https://api.resend.com/domains",
                    headers={"Authorization": f"Bearer {api_key}"},
                )
            if resp.status_code == 200:
                if sender_domain and sender_domain != "resend.dev":
                    try:
                        domains_data = resp.json().get("data") or []
                        matched = next(
                            (
                                d
                                for d in domains_data
                                if str(d.get("name") or "").strip().lower() == sender_domain
                            ),
                            None,
                        )
                        if matched is None or str(matched.get("status") or "").lower() != "verified":
                            return (
                                False,
                                f"Your sending domain ({sender_domain}) is not verified in Resend. "
                                "Verify the domain and its DNS records before sending emails.",
                            )
                    except Exception:
                        pass
                return True, "Connected to Resend HTTPS API (api.resend.com) and domain verified."
            if resp.status_code in (401, 403):
                detail = resp.text[:200]
                if "restricted" in detail.lower():
                    return True, "Connected to Resend HTTPS API (send-only API key)."
                return False, f"Resend API key authentication failed (HTTP {resp.status_code})."
            return True, f"Connected to Resend HTTPS API (HTTP {resp.status_code})."
        except httpx.ConnectTimeout:
            last_err = "Connection to api.resend.com:443 timed out."
        except httpx.ReadTimeout:
            last_err = "Timed out waiting for response from api.resend.com."
        except httpx.ConnectError as exc:
            last_err = _classify_network_error(exc, api_key)
            continue
        except httpx.RequestError as exc:
            last_err = _classify_network_error(exc, api_key)
    return False, last_err


def _get_gmail_access_token(cfg: dict, *, force_refresh: bool = False) -> str:
    """Exchange GOOGLE_REFRESH_TOKEN for a short-lived Gmail API access token with in-memory caching."""
    client_id = (cfg.get("google_client_id") or "").strip()
    client_secret = (cfg.get("google_client_secret") or "").strip()
    refresh_token = (cfg.get("google_refresh_token") or "").strip()
    if not client_id or not client_secret or not refresh_token:
        raise RuntimeError(
            "Gmail API OAuth credentials incomplete: set GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, and GOOGLE_REFRESH_TOKEN."
        )

    now = time.monotonic()
    with _gmail_token_lock:
        if (
            not force_refresh
            and _gmail_token_cache.get("access_token")
            and _gmail_token_cache.get("client_id") == client_id
            and float(_gmail_token_cache.get("expires_at") or 0.0) > now + 30.0
        ):
            return str(_gmail_token_cache["access_token"])

        timeout = float(cfg.get("timeout") or 30.0)
        try:
            with httpx.Client(timeout=httpx.Timeout(timeout, connect=10.0)) as client:
                resp = client.post(
                    GOOGLE_OAUTH_TOKEN_URL,
                    data={
                        "client_id": client_id,
                        "client_secret": client_secret,
                        "refresh_token": refresh_token,
                        "grant_type": "refresh_token",
                    },
                )
        except httpx.TimeoutException as exc:
            raise RuntimeError("Timed out refreshing Google OAuth access token.") from exc
        except httpx.RequestError as exc:
            raise RuntimeError(
                f"Unable to reach Google OAuth token endpoint ({type(exc).__name__})."
            ) from exc

        if resp.status_code >= 400:
            err_code = ""
            err_desc = ""
            try:
                err_data = resp.json()
                err_code = str(err_data.get("error") or "")
                err_desc = str(err_data.get("error_description") or "")
            except Exception:
                err_desc = resp.text[:200]
            err_desc = _sanitize_secret(
                _sanitize_secret(err_desc, client_secret), refresh_token
            )
            if err_code == "invalid_grant":
                raise RuntimeError(
                    "Google OAuth refresh token expired or revoked (invalid_grant). "
                    "Re-authorize via OAuth Playground and update GOOGLE_REFRESH_TOKEN."
                )
            raise RuntimeError(
                f"Google OAuth token refresh failed (HTTP {resp.status_code} {err_code}): {err_desc[:200]}"
            )

        data = resp.json()
        access_token = str(data.get("access_token") or "").strip()
        if not access_token:
            raise RuntimeError("Google OAuth token endpoint did not return an access_token.")
        expires_in = int(data.get("expires_in") or 3600)
        _gmail_token_cache["access_token"] = access_token
        _gmail_token_cache["expires_at"] = time.monotonic() + max(60, expires_in - 60)
        _gmail_token_cache["client_id"] = client_id
        return access_token


def _probe_gmail_connectivity(cfg: dict) -> tuple[bool, str]:
    """Verify Google OAuth refresh token exchange and HTTPS connectivity to Gmail API."""
    try:
        _get_gmail_access_token(cfg, force_refresh=True)
        return True, f"Connected and authenticated to Gmail REST API over HTTPS ({cfg.get('from_email')})."
    except Exception as exc:
        return False, str(exc)[:300]


def verify_resend_configuration(
    db: Session | None = None, *, check_connectivity: bool = True
) -> dict:
    """Validate active email provider (Gmail API or Resend), sender email, and connectivity."""
    cfg = get_effective_email_config(db)
    if cfg.get("active_provider") == "GMAIL_API":
        if cfg.get("sender_error"):
            return {
                "ok": False,
                "message": cfg["sender_error"],
                "resend_configured": False,
                "has_resend_api_key": False,
                "has_webhook_secret": cfg["has_webhook_secret"],
                "sender_email": cfg["from_email"],
                "reply_to_email": cfg["reply_to"],
            }
        if not cfg.get("gmail_configured"):
            return {
                "ok": False,
                "message": "Gmail API OAuth configuration incomplete: set GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REFRESH_TOKEN, and EMAIL_FROM.",
                "resend_configured": False,
                "has_resend_api_key": False,
                "has_webhook_secret": cfg["has_webhook_secret"],
                "sender_email": cfg["from_email"],
                "reply_to_email": cfg["reply_to"],
            }
        if check_connectivity:
            conn_ok, conn_msg = _probe_gmail_connectivity(cfg)
            if not conn_ok:
                return {
                    "ok": False,
                    "message": conn_msg,
                    "resend_configured": False,
                    "has_resend_api_key": True,
                    "has_webhook_secret": cfg["has_webhook_secret"],
                    "sender_email": cfg["from_email"],
                    "reply_to_email": cfg["reply_to"],
                }
        return {
            "ok": True,
            "message": f"Gmail REST API (OAuth2 HTTPS) is configured and authenticated ({cfg['from_email']}).",
            "resend_configured": True,
            "has_resend_api_key": True,
            "has_webhook_secret": cfg["has_webhook_secret"],
            "sender_email": cfg["from_email"],
            "reply_to_email": cfg["reply_to"],
        }

    if not cfg["has_resend_api_key"]:
        return {
            "ok": False,
            "message": "Resend configuration incomplete: missing RESEND_API_KEY (must start with 're_').",
            "resend_configured": False,
            "has_resend_api_key": False,
            "has_webhook_secret": cfg["has_webhook_secret"],
            "sender_email": cfg["from_email"],
            "reply_to_email": cfg["reply_to"],
        }

    if cfg.get("sender_error"):
        return {
            "ok": False,
            "message": cfg["sender_error"],
            "resend_configured": False,
            "has_resend_api_key": True,
            "has_webhook_secret": cfg["has_webhook_secret"],
            "sender_email": cfg["from_email"],
            "reply_to_email": cfg["reply_to"],
        }

    if check_connectivity:
        sender_domain = _extract_sender_domain(cfg["from_email"])
        conn_ok, conn_msg = _probe_resend_connectivity(
            cfg["resend_api_key"],
            timeout=float(cfg.get("timeout") or 8.0),
            sender_domain=sender_domain,
        )
        if not conn_ok:
            return {
                "ok": False,
                "message": conn_msg,
                "resend_configured": False,
                "has_resend_api_key": True,
                "has_webhook_secret": cfg["has_webhook_secret"],
                "sender_email": cfg["from_email"],
                "reply_to_email": cfg["reply_to"],
            }

    webhook_note = (
        "Webhook signing secret is configured."
        if cfg["has_webhook_secret"]
        else "Warning: RESEND_WEBHOOK_SECRET is not set; delivery webhooks will be rejected."
    )
    return {
        "ok": True,
        "message": f"Resend HTTPS API is configured and reachable ({cfg['from_email']}). {webhook_note}",
        "resend_configured": True,
        "has_resend_api_key": True,
        "has_webhook_secret": cfg["has_webhook_secret"],
        "sender_email": cfg["from_email"],
        "reply_to_email": cfg["reply_to"],
    }


def build_team_confirmation_text(team: Team, recipient: TeamMember) -> str:
    members_sorted = sorted(team.members, key=lambda m: m.member_order)
    leader_member = next(
        (m for m in members_sorted if m.is_leader),
        members_sorted[0] if members_sorted else None,
    )
    leader_name = leader_member.student_name if leader_member else ""
    from app.services.validation import resolve_team_academic_year

    academic_year, _, _ = resolve_team_academic_year(team.team_number)
    alloc = getattr(team, "faculty_allocation", None)
    faculty_obj = getattr(alloc, "faculty", None) if alloc is not None else None
    faculty_line = (
        f"Faculty Guide: {faculty_obj.name}\n"
        f"Faculty Approval Status: {getattr(team, 'approval_status', 'PENDING') or 'PENDING'}\n"
        if faculty_obj is not None
        else f"Faculty Approval Status: {getattr(team, 'approval_status', 'NOT_SELECTED') or 'NOT_SELECTED'}\n"
    )

    table_lines = [
        "| S.No | Student Name | Registration Number | Mobile Number | Email Address |",
        "|---|---|---|---|---|",
    ]
    for idx, m in enumerate(members_sorted, start=1):
        table_lines.append(
            f"| {idx} | {m.student_name} | {m.registration_number} | {m.mobile_number} | {m.email} |"
        )
    table_block = "\n".join(table_lines)

    return (
        f"Dear {recipient.student_name},\n\n"
        "Congratulations! You have successfully registered for your assignment group.\n\n"
        "Student & Team Registration Details:\n"
        f"Student Name: {recipient.student_name}\n"
        f"Registration Number: {recipient.registration_number}\n"
        f"Academic Year: {academic_year}\n"
        f"Team ID: {team.team_number}\n"
        f"Team Type: {team.team_size}P ({team.team_size} Members)\n"
        f"Group: {team.group_name}\n"
        f"Team Leader Name: {leader_name}\n"
        f"{faculty_line}\n"
        "Complete Team Details:\n\n"
        f"{table_block}\n\n"
        "Regards,\n"
        "Assignment Team Registration Portal\n"
        "College Administration\n"
    )


def build_team_confirmation_html(team: Team, recipient: TeamMember) -> str:
    members_sorted = sorted(team.members, key=lambda m: m.member_order)
    leader_member = next(
        (m for m in members_sorted if m.is_leader),
        members_sorted[0] if members_sorted else None,
    )
    leader_name = leader_member.student_name if leader_member else ""

    rows_html = []
    for idx, m in enumerate(members_sorted, start=1):
        rows_html.append(
            "<tr>"
            f"<td style='padding:8px;border:1px solid #cbd5e1;text-align:center;'>{idx}</td>"
            f"<td style='padding:8px;border:1px solid #cbd5e1;'>{html.escape(m.student_name)}</td>"
            f"<td style='padding:8px;border:1px solid #cbd5e1;font-family:monospace;'>{html.escape(m.registration_number)}</td>"
            f"<td style='padding:8px;border:1px solid #cbd5e1;'>{html.escape(m.mobile_number)}</td>"
            f"<td style='padding:8px;border:1px solid #cbd5e1;'>{html.escape(m.email)}</td>"
            "</tr>"
        )

    return (
        "<div style='font-family:Segoe UI,Arial,sans-serif;color:#010D47;line-height:1.5;'>"
        f"<p>Dear <strong>{html.escape(recipient.student_name)}</strong>,</p>"
        "<p>Congratulations! You have successfully registered for your assignment group.</p>"
        "<p><strong>Team Registration Details:</strong><br/>"
        f"Team Number: <strong>{html.escape(team.team_number)}</strong><br/>"
        f"Group: <strong>{html.escape(team.group_name)}</strong><br/>"
        f"Team Leader Name: <strong>{html.escape(leader_name)}</strong><br/>"
        f"Team Size: <strong>{team.team_size}</strong></p>"
        "<p><strong>Complete Team Details:</strong></p>"
        "<table style='border-collapse:collapse;width:100%;max-width:720px;font-size:13px;'>"
        "<thead><tr style='background:#010D47;color:#ffffff;'>"
        "<th style='padding:8px;border:1px solid #010D47;'>S.No</th>"
        "<th style='padding:8px;border:1px solid #010D47;text-align:left;'>Student Name</th>"
        "<th style='padding:8px;border:1px solid #010D47;text-align:left;'>Registration Number</th>"
        "<th style='padding:8px;border:1px solid #010D47;text-align:left;'>Mobile Number</th>"
        "<th style='padding:8px;border:1px solid #010D47;text-align:left;'>Email Address</th>"
        "</tr></thead>"
        f"<tbody>{''.join(rows_html)}</tbody>"
        "</table>"
        "<p style='margin-top:20px;'>Regards,<br/>"
        "Assignment Team Registration Portal<br/>"
        "College Administration</p>"
        "</div>"
    )


def build_individual_email_message(
    team: Team, recipient: TeamMember, from_header: str
) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = EMAIL_SUBJECT
    msg["From"] = from_header
    # Strictly single recipient in To header; never set Cc or Bcc.
    msg["To"] = recipient.email.strip()
    msg.set_content(build_team_confirmation_text(team, recipient))
    msg.add_alternative(build_team_confirmation_html(team, recipient), subtype="html")
    return msg


def _sanitize_secret(text: str, secret: str) -> str:
    if secret and secret in text:
        return text.replace(secret, "***")
    return text


def _classify_network_error(exc: Exception, api_key: str = "") -> str:
    """Classify DNS, TLS, connection, and timeout errors without exposing API keys."""
    raw = _sanitize_secret(str(exc).strip(), api_key)
    cause = getattr(exc, "__cause__", None)
    cause_str = _sanitize_secret(str(cause).strip(), api_key) if cause else ""
    combined = f"{raw} {cause_str}".lower()

    if isinstance(cause, socket.gaierror) or "name or service not known" in combined or "getaddrinfo failed" in combined or "nodename nor servname" in combined:
        return f"Resend DNS resolution failed for api.resend.com: {raw[:220]}"
    if isinstance(cause, ssl.SSLError) or "ssl" in combined or "certificate" in combined or "tls" in combined:
        return f"Resend TLS/SSL handshake failed: {raw[:220]}"
    if isinstance(exc, httpx.ConnectTimeout):
        return "Resend API connection timed out while connecting to api.resend.com:443."
    if isinstance(exc, httpx.ReadTimeout):
        return "Resend API read timed out waiting for response from api.resend.com."
    if isinstance(exc, httpx.ConnectError):
        detail = f" ({raw[:220]})" if raw else ""
        return f"Unable to establish HTTPS connection to api.resend.com:443{detail}"
    return f"Resend API network error ({type(exc).__name__}): {raw[:220]}"


def _resend_http_send(msg: EmailMessage, cfg: dict) -> str | None:
    """Send email via Resend HTTPS REST API with IPv4 fallback and exponential backoff."""
    api_key = (cfg.get("resend_api_key") or "").strip()
    if not api_key.startswith("re_"):
        raise RuntimeError("Resend API key (starting with 're_') is not configured.")

    from_email = (cfg.get("from_email") or "").strip()
    sender_ok, sender_err = validate_sender_email(from_email)
    if not sender_ok:
        raise RuntimeError(sender_err or "Resend sender email (EMAIL_FROM) is not configured.")

    from_header = msg["From"]
    to_addr = msg["To"]
    subject = msg["Subject"]

    text_part = msg.get_body(preferencelist=("plain",))
    html_part = msg.get_body(preferencelist=("html",))
    payload: dict = {
        "from": from_header,
        "to": [to_addr],
        "subject": subject,
    }
    if html_part is not None:
        payload["html"] = html_part.get_content()
    if text_part is not None:
        payload["text"] = text_part.get_content()
    if "html" not in payload and "text" not in payload:
        payload["text"] = msg.get_content()

    reply_to = (cfg.get("reply_to") or "").strip()
    if reply_to:
        payload["reply_to"] = reply_to

    read_timeout = float(cfg.get("timeout") or settings.EMAIL_TIMEOUT_SECONDS or 15)
    connect_timeout = min(10.0, read_timeout)
    http_timeout = httpx.Timeout(
        read_timeout, connect=connect_timeout, read=read_timeout, write=read_timeout, pool=5.0
    )
    max_retries = int(cfg.get("max_retries") or settings.EMAIL_MAX_RETRIES or 3)

    last_exc: Exception | None = None
    force_ipv4 = False
    for attempt in range(1, max_retries + 1):
        transport = httpx.HTTPTransport(local_address="0.0.0.0") if force_ipv4 else None
        try:
            with httpx.Client(timeout=http_timeout, transport=transport) as client:
                resp = client.post(
                    RESEND_API_ENDPOINT,
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
        except httpx.ConnectError as exc:
            # First ConnectError on dual-stack/IPv6? Immediately try IPv4-only fallback.
            if not force_ipv4:
                force_ipv4 = True
                try:
                    with httpx.Client(
                        timeout=http_timeout,
                        transport=httpx.HTTPTransport(local_address="0.0.0.0"),
                    ) as ipv4_client:
                        resp = ipv4_client.post(
                            RESEND_API_ENDPOINT,
                            headers={
                                "Authorization": f"Bearer {api_key}",
                                "Content-Type": "application/json",
                            },
                            json=payload,
                        )
                except httpx.RequestError as ipv4_exc:
                    err_msg = _classify_network_error(ipv4_exc, api_key)
                    logger.warning(
                        "Resend API attempt %s/%s failed (IPv4 fallback): %s",
                        attempt,
                        max_retries,
                        err_msg,
                    )
                    last_exc = RuntimeError(err_msg)
                    if attempt < max_retries:
                        time.sleep(min(1.0 * (2 ** (attempt - 1)), 8.0))
                        continue
                    raise last_exc from ipv4_exc
            else:
                err_msg = _classify_network_error(exc, api_key)
                logger.warning(
                    "Resend API attempt %s/%s failed: %s", attempt, max_retries, err_msg
                )
                last_exc = RuntimeError(err_msg)
                if attempt < max_retries:
                    time.sleep(min(1.0 * (2 ** (attempt - 1)), 8.0))
                    continue
                raise last_exc from exc
        except httpx.TimeoutException as exc:
            err_msg = _classify_network_error(exc, api_key)
            logger.warning(
                "Resend API timeout on attempt %s/%s: %s", attempt, max_retries, err_msg
            )
            last_exc = RuntimeError(err_msg)
            if attempt < max_retries:
                time.sleep(min(1.0 * (2 ** (attempt - 1)), 8.0))
                continue
            raise last_exc from exc
        except httpx.RequestError as exc:
            err_msg = _classify_network_error(exc, api_key)
            logger.warning(
                "Resend API request error on attempt %s/%s: %s", attempt, max_retries, err_msg
            )
            last_exc = RuntimeError(err_msg)
            if attempt < max_retries:
                time.sleep(min(1.0 * (2 ** (attempt - 1)), 8.0))
                continue
            raise last_exc from exc

        if resp.status_code == 429 or resp.status_code >= 500:
            detail = _sanitize_secret(resp.text[:300], api_key)
            last_exc = RuntimeError(f"Resend API HTTP {resp.status_code}: {detail}")
            if attempt < max_retries:
                retry_after_raw = resp.headers.get("retry-after")
                try:
                    delay = (
                        max(0.5, min(float(retry_after_raw), 8.0))
                        if retry_after_raw
                        else min(1.0 * (2 ** (attempt - 1)), 8.0)
                    )
                except ValueError:
                    delay = min(1.0 * (2 ** (attempt - 1)), 8.0)
                time.sleep(delay)
                continue
            raise last_exc

        if resp.status_code >= 400:
            detail = _sanitize_secret(resp.text[:400], api_key)
            err_name = ""
            err_msg = detail
            try:
                err_json = resp.json()
                if isinstance(err_json, dict):
                    err_name = str(err_json.get("name") or "").lower()
                    err_msg = _sanitize_secret(
                        str(err_json.get("message") or detail)[:300], api_key
                    )
            except Exception:
                pass

            if resp.status_code == 401:
                raise RuntimeError(f"Resend API HTTP 401 (invalid API key): {err_msg}")
            if resp.status_code == 403:
                sender_domain = _extract_sender_domain(from_email)
                if (
                    err_name == "validation_error"
                    or "not verified" in err_msg.lower()
                    or "domain" in err_msg.lower()
                ):
                    raise RuntimeError(
                        f"Your sending domain ({sender_domain or 'configured sender'}) is not verified in Resend. "
                        f"Verify the domain and its DNS records before sending emails. (Provider error: {err_msg})"
                    )
                raise RuntimeError(f"Resend API HTTP 403: {err_msg}")
            raise RuntimeError(f"Resend API HTTP {resp.status_code}: {err_msg}")

        try:
            data = resp.json()
            return data.get("id") if isinstance(data, dict) else None
        except Exception:
            return None

    raise last_exc or RuntimeError("Resend API request failed.")


def _gmail_api_send(msg: EmailMessage, cfg: dict) -> str | None:
    """Send an EmailMessage via Gmail REST API over HTTPS (port 443) using OAuth2 refresh token."""
    if not msg.get("Message-ID"):
        domain = _extract_sender_domain(cfg.get("from_email")) or "rgmcet.edu.in"
        msg["Message-ID"] = f"<portal-{int(time.time() * 1000)}-{os.urandom(4).hex()}@{domain}>"

    raw_encoded = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")
    timeout = float(cfg.get("timeout") or settings.EMAIL_TIMEOUT_SECONDS or 30)
    max_retries = int(cfg.get("max_retries") or settings.EMAIL_MAX_RETRIES or 3)
    http_timeout = httpx.Timeout(timeout, connect=10.0, read=timeout, write=timeout, pool=5.0)

    last_exc: Exception | None = None
    force_refresh = False
    for attempt in range(1, max_retries + 1):
        access_token = _get_gmail_access_token(cfg, force_refresh=force_refresh)
        force_refresh = False
        try:
            with httpx.Client(timeout=http_timeout) as client:
                resp = client.post(
                    GMAIL_API_SEND_URL,
                    headers={
                        "Authorization": f"Bearer {access_token}",
                        "Content-Type": "application/json",
                    },
                    json={"raw": raw_encoded},
                )
        except httpx.TimeoutException as exc:
            last_exc = RuntimeError("Gmail API request timed out.")
            if attempt < max_retries:
                time.sleep(min(1.0 * (2 ** (attempt - 1)), 8.0))
                continue
            raise last_exc from exc
        except httpx.RequestError as exc:
            last_exc = RuntimeError(f"Gmail API network error ({type(exc).__name__}).")
            if attempt < max_retries:
                time.sleep(min(1.0 * (2 ** (attempt - 1)), 8.0))
                continue
            raise last_exc from exc

        if resp.status_code == 401 and attempt < max_retries:
            force_refresh = True
            continue

        if resp.status_code in (429, 500, 502, 503, 504):
            detail = _sanitize_secret(resp.text[:300], access_token)
            last_exc = RuntimeError(f"Gmail API HTTP {resp.status_code}: {detail}")
            if attempt < max_retries:
                retry_after_raw = resp.headers.get("retry-after")
                try:
                    delay = (
                        max(1.0, min(float(retry_after_raw), 10.0))
                        if retry_after_raw
                        else min(1.0 * (2 ** (attempt - 1)), 8.0)
                    )
                except ValueError:
                    delay = min(1.0 * (2 ** (attempt - 1)), 8.0)
                time.sleep(delay)
                continue
            raise last_exc

        if resp.status_code >= 400:
            detail = _sanitize_secret(resp.text[:400], access_token)
            if resp.status_code == 403 and "quota" in detail.lower():
                raise RuntimeError(f"Gmail API sending quota exceeded: {detail[:250]}")
            raise RuntimeError(f"Gmail API HTTP {resp.status_code}: {detail[:300]}")

        try:
            data = resp.json()
            return str(data.get("id")) if isinstance(data, dict) and data.get("id") else None
        except Exception:
            return None

    raise last_exc or RuntimeError("Gmail API send failed.")


def _dispatch_via_resend(
    msg: EmailMessage,
    cfg: dict,
    send_fn: Callable[[EmailMessage], None] | None = None,
) -> tuple[str, str | None]:
    """Dispatch message exclusively via Gmail REST API over HTTPS (or injected test sender)."""
    if send_fn is not None:
        send_fn(msg)
        return "GMAIL_API", None

    if not cfg.get("gmail_configured"):
        raise RuntimeError(
            cfg.get("sender_error")
            or "Gmail API OAuth is not configured. Set GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REFRESH_TOKEN, and EMAIL_FROM."
        )

    msg_id = _gmail_api_send(msg, cfg)
    return "GMAIL_API", msg_id


def send_resend_test_email(
    db: Session,
    recipient_email: str | None = None,
    send_fn: Callable[[EmailMessage], None] | None = None,
) -> dict:
    """Send a test email through Resend HTTPS API."""
    cfg = get_effective_email_config(db)
    target_email = (recipient_email or cfg.get("from_email") or "").strip().lower()

    if not target_email or not VALID_EMAIL_RE.match(target_email):
        return {
            "ok": False,
            "message": "Enter a valid test recipient email address.",
            "test_email_sent": False,
            "recipient_email": target_email or None,
            "provider_message_id": None,
        }

    if not cfg.get("resend_configured") and send_fn is None:
        return {
            "ok": False,
            "message": cfg.get("sender_error")
            or "Resend API key or EMAIL_FROM sender address is not configured.",
            "test_email_sent": False,
            "recipient_email": target_email,
            "provider_message_id": None,
        }

    from_email = cfg.get("from_email") or "noreply@college.edu"
    from_name = cfg.get("from_name") or "Assignment Team Registration Portal"
    msg = EmailMessage()
    msg["Subject"] = "Resend Test - Assignment Team Registration"
    msg["From"] = formataddr((from_name, from_email))
    msg["To"] = target_email
    msg.set_content(
        "This is a test email from Assignment Team Registration sent via Resend HTTPS API.\n\n"
        f"Sender: {from_email}\n"
        f"Reply-To: {cfg.get('reply_to') or 'Not configured'}\n"
    )

    try:
        _, provider_msg_id = _dispatch_via_resend(msg, cfg, send_fn=send_fn)
    except Exception as exc:
        logger.warning("Resend test email failed for %s: %s", target_email, exc)
        return {
            "ok": False,
            "message": str(exc)[:400],
            "test_email_sent": False,
            "recipient_email": target_email,
            "provider_message_id": None,
        }

    logger.info("Gmail API test email sent to %s (id=%s)", target_email, provider_msg_id)
    return {
        "ok": True,
        "message": f"Test email submitted successfully to {target_email} via Gmail REST API.",
        "test_email_sent": True,
        "recipient_email": target_email,
        "provider_message_id": provider_msg_id,
    }


def _resolve_member_email(member: TeamMember) -> str:
    """Resolve recipient email from member or linked Student record (never RESEND_REPLY_TO)."""
    student_email = (
        member.student.email if getattr(member, "student", None) is not None else None
    )
    return (student_email or member.email or "").strip().lower()


def ensure_team_email_logs(
    db: Session, team: Team, *, commit: bool = True
) -> list[EmailLog]:
    existing_by_member_id: dict[int, EmailLog] = {}
    existing_by_email: dict[str, EmailLog] = {}
    for log in team.email_logs:
        if (getattr(log, "notification_type", "TEAM_REGISTRATION") or "TEAM_REGISTRATION") != "TEAM_REGISTRATION":
            continue
        if log.team_member_id is not None:
            existing_by_member_id[log.team_member_id] = log
        existing_by_email[log.recipient_email.strip().lower()] = log

    logs: list[EmailLog] = []
    for member in sorted(team.members, key=lambda m: m.member_order):
        addr = _resolve_member_email(member)
        if not addr:
            continue
        if member.email != addr:
            member.email = addr
        existing = existing_by_member_id.get(member.id) or existing_by_email.get(addr)
        if existing is not None:
            if existing.team_member_id is None:
                existing.team_member_id = member.id
            if existing.student_id is None and member.student_id is not None:
                existing.student_id = member.student_id
            if existing.recipient_email != addr:
                existing.recipient_email = addr
            logs.append(existing)
        else:
            log = EmailLog(
                team_id=team.id,
                team_member_id=member.id,
                student_id=member.student_id,
                notification_type="TEAM_REGISTRATION",
                idempotency_key=f"TEAM_REGISTRATION:team:{team.id}:member:{member.id}",
                recipient_name=member.student_name,
                recipient_email=addr,
                subject=EMAIL_SUBJECT,
                primary_provider="GMAIL_API",
                fallback_provider=None,
                status="PENDING",
                attempts=0,
            )
            db.add(log)
            existing_by_email[addr] = log
            existing_by_member_id[member.id] = log
            logs.append(log)

    if commit:
        db.commit()
    else:
        db.flush()
    return logs


def send_team_confirmation_emails(
    db: Session,
    team_id: int,
    send_fn: Callable[[EmailMessage], None] | None = None,
    *,
    eff: dict | None = None,
) -> dict:
    team = (
        db.query(Team)
        .options(
            joinedload(Team.members).joinedload(TeamMember.student),
            joinedload(Team.email_logs),
        )
        .populate_existing()
        .filter(Team.id == team_id)
        .first()
    )
    if team is None:
        raise ValueError(f"Team {team_id} not found.")

    eff = eff or get_effective_email_config(db)
    from_email = eff.get("from_email") or "noreply@college.edu"
    from_name = eff.get("from_name") or "Assignment Team Registration Portal"
    from_header = formataddr((from_name, from_email))
    logs = ensure_team_email_logs(db, team)
    log_ids = [log.id for log in logs]
    members_by_id = {m.id: m for m in team.members}
    members_by_email = {
        m.email.strip().lower(): m for m in team.members if (m.email or "").strip()
    }

    attempted_now = 0
    sent_now = 0
    failed_now = 0
    skipped_already_sent = 0
    abort_transport_error: str | None = None

    for log_id in log_ids:
        log = db.query(EmailLog).filter(EmailLog.id == log_id).one()
        if log.status in ("SENT", "ACCEPTED", "DELIVERED"):
            skipped_already_sent += 1
            continue

        attempted_now += 1
        log.primary_provider = "RESEND"
        log.fallback_provider = None

        if abort_transport_error is not None:
            log.status = "FAILED"
            log.attempts += 1
            log.error_message = abort_transport_error[:500]
            db.commit()
            failed_now += 1
            continue

        recipient = members_by_id.get(log.team_member_id) or members_by_email.get(
            log.recipient_email.lower()
        )
        if recipient is None:
            log.status = "FAILED"
            log.attempts += 1
            log.error_message = "Associated team member record not found."
            db.commit()
            failed_now += 1
            continue

        addr = log.recipient_email.strip()
        if not VALID_EMAIL_RE.match(addr):
            log.status = "FAILED"
            log.attempts += 1
            log.error_message = "Invalid recipient email address."
            db.commit()
            failed_now += 1
            continue

        log.status = "SENDING"
        db.commit()

        msg = build_individual_email_message(team, recipient, from_header)
        try:
            provider_used, provider_msg_id = _dispatch_via_resend(
                msg, eff, send_fn=send_fn
            )
        except Exception as exc:
            err_text = str(exc)[:500]
            lower_err = err_text.lower()
            if (
                "http 401" in lower_err
                or "http 403" in lower_err
                or "is not configured" in lower_err
                or "cannot be used as the resend sender" in lower_err
                or "is a placeholder" in lower_err
            ):
                abort_transport_error = err_text
            log.status = "FAILED"
            log.attempts += 1
            log.error_message = err_text
            db.commit()
            failed_now += 1
        else:
            log.status = "ACCEPTED"
            log.provider_used = provider_used
            if provider_msg_id:
                log.provider_message_id = provider_msg_id
            log.attempts += 1
            log.error_message = None
            log.sent_at = datetime.now(timezone.utc)
            db.commit()
            sent_now += 1

    all_logs = (
        db.query(EmailLog)
        .filter(EmailLog.team_id == team.id)
        .order_by(EmailLog.id.asc())
        .all()
    )
    return {
        "team_id": team.id,
        "team_number": team.team_number,
        "total_recipients": len(all_logs),
        "attempted_now": attempted_now,
        "sent_now": sent_now,
        "failed_now": failed_now,
        "skipped_already_sent": skipped_already_sent,
        "total_sent": sum(
            1 for l in all_logs if l.status in ("SENT", "ACCEPTED", "DELIVERED")
        ),
        "total_failed": sum(1 for l in all_logs if l.status == "FAILED"),
        "total_pending": sum(1 for l in all_logs if l.status in ("PENDING", "SENDING")),
    }


def _trigger_background_email_queue(
    notification_types: tuple[str, ...] | list[str] | None = None,
) -> bool:
    """Start a single background worker to drain all due PENDING EmailLog jobs without blocking HTTP."""
    global _bulk_queue_running, _bulk_queue_all_types
    with _bulk_queue_lock:
        if notification_types is None:
            _bulk_queue_all_types = True
        if _bulk_queue_running:
            return False
        _bulk_queue_running = True
        if notification_types is None:
            _bulk_queue_all_types = True

    def _drain() -> None:
        global _bulk_queue_running, _bulk_queue_all_types
        try:
            while True:
                if _quota_pause_state.get("paused"):
                    break
                with _bulk_queue_lock:
                    active_types = None if _bulk_queue_all_types else notification_types
                res = process_pending_email_queue(
                    batch_size=40,
                    notification_types=active_types,
                )
                if res.get("processed", 0) == 0:
                    break
                time.sleep(0.2)
        except Exception:
            logger.exception("Background email queue drain failed")
        finally:
            with _bulk_queue_lock:
                _bulk_queue_running = False
                _bulk_queue_all_types = False

    _EMAIL_EXECUTOR.submit(_drain)
    return True


def retry_all_failed_emails(
    db: Session,
    send_fn: Callable[[EmailMessage], None] | None = None,
) -> dict:
    if send_fn is not None:
        team_ids = [
            row[0]
            for row in db.query(EmailLog.team_id)
            .filter(EmailLog.status.in_(("FAILED", "PENDING")))
            .distinct()
            .all()
        ]
        teams_processed = 0
        sent_now = 0
        failed_now = 0
        skipped_already_sent = 0

        for tid in team_ids:
            res = send_team_confirmation_emails(db, tid, send_fn=send_fn)
            teams_processed += 1
            sent_now += res["sent_now"]
            failed_now += res["failed_now"]
            skipped_already_sent += res["skipped_already_sent"]

        return {
            "teams_processed": teams_processed,
            "sent_now": sent_now,
            "failed_now": failed_now,
            "skipped_already_sent": skipped_already_sent,
        }

    eff = get_effective_email_config(db)
    if not eff.get("gmail_configured"):
        raise ValueError(
            eff.get("sender_error")
            or "Gmail API OAuth is not configured. Set GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REFRESH_TOKEN, and EMAIL_FROM."
        )

    logs = (
        db.query(EmailLog)
        .options(
            joinedload(EmailLog.team).joinedload(Team.members).joinedload(TeamMember.student),
            joinedload(EmailLog.team).joinedload(Team.faculty_allocation),
        )
        .filter(EmailLog.status.in_(("FAILED", "PENDING")))
        .all()
    )
    team_ids: set[int] = set()
    for log in logs:
        team_ids.add(log.team_id)
        log.primary_provider = "GMAIL_API"
        log.status = "PENDING"
        log.next_retry_at = None
        if not log.payload_json and log.team is not None:
            recipient = next(
                (m for m in log.team.members if m.id == log.team_member_id),
                None,
            )
            if recipient is not None:
                log.payload_json = json.dumps(
                    {
                        "subject": log.subject or EMAIL_SUBJECT,
                        "text": build_team_confirmation_text(log.team, recipient),
                        "html": build_team_confirmation_html(log.team, recipient),
                    }
                )
    db.commit()
    if logs:
        _trigger_background_email_queue()

    return {
        "teams_processed": len(team_ids),
        "sent_now": 0,
        "failed_now": 0,
        "skipped_already_sent": 0,
    }


def preview_bulk_student_emails(db: Session) -> dict:
    """Compute pre-send recipient breakdown across all registered 2P/3P/4P team members."""
    members = (
        db.query(TeamMember)
        .join(Team, Team.id == TeamMember.team_id)
        .options(joinedload(TeamMember.student))
        .filter(Team.team_size.in_((2, 3, 4)))
        .all()
    )
    total_registered_students = len(members)
    seen_emails: set[str] = set()
    duplicate_addresses = 0
    missing_addresses = 0
    valid_by_email: list[str] = []

    for m in members:
        addr = _resolve_member_email(m)
        if not addr or not VALID_EMAIL_RE.match(addr):
            missing_addresses += 1
            continue
        if addr in seen_emails:
            duplicate_addresses += 1
            continue
        seen_emails.add(addr)
        valid_by_email.append(addr)

    sent_emails = {
        (row[0] or "").strip().lower()
        for row in db.query(EmailLog.recipient_email)
        .filter(
            EmailLog.notification_type == "TEAM_REGISTRATION",
            EmailLog.status.in_(("SENT", "ACCEPTED", "DELIVERED")),
        )
        .all()
        if row[0]
    }
    already_sent_count = sum(1 for addr in valid_by_email if addr in sent_emails)
    eligible_recipients = len(valid_by_email) - already_sent_count

    team_member_emails: dict[int, list[str]] = {}
    for m in members:
        addr = _resolve_member_email(m)
        if addr and VALID_EMAIL_RE.match(addr):
            team_member_emails.setdefault(m.team_id, []).append(addr)

    fully_notified_teams = 0
    partially_notified_teams = 0
    for addrs in team_member_emails.values():
        sent_in_team = sum(1 for a in addrs if a in sent_emails)
        if sent_in_team >= len(addrs) and len(addrs) > 0:
            fully_notified_teams += 1
        elif sent_in_team > 0:
            partially_notified_teams += 1

    return {
        "total_registered_students": total_registered_students,
        "valid_email_addresses": len(valid_by_email),
        "duplicate_addresses": duplicate_addresses,
        "missing_addresses": missing_addresses,
        "already_sent_count": already_sent_count,
        "eligible_recipients": eligible_recipients,
        "fully_notified_teams": fully_notified_teams,
        "partially_notified_teams": partially_notified_teams,
    }


def send_all_registered_team_emails(
    db: Session,
    send_fn: Callable[[EmailMessage], None] | None = None,
    *,
    limit_teams: int | None = None,
) -> dict:
    """Admin-triggered bulk queue across registered teams (sizes 2, 3, 4), skipping already-sent recipients."""
    eff = get_effective_email_config(db)
    if send_fn is None and not eff.get("gmail_configured"):
        raise ValueError(
            eff.get("sender_error")
            or "Gmail API OAuth is not configured. Set GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REFRESH_TOKEN, and EMAIL_FROM."
        )

    if send_fn is not None:
        query = db.query(Team.id).order_by(Team.team_number.asc())
        if limit_teams is not None and limit_teams > 0:
            query = query.limit(limit_teams)
        team_ids = [row[0] for row in query.all()]
        teams_processed = 0
        sent_now = 0
        failed_now = 0
        skipped_already_sent = 0

        for tid in team_ids:
            res = send_team_confirmation_emails(db, tid, send_fn=send_fn, eff=eff)
            teams_processed += 1
            sent_now += res["sent_now"]
            failed_now += res["failed_now"]
            skipped_already_sent += res["skipped_already_sent"]

        return {
            "teams_processed": teams_processed,
            "sent_now": sent_now,
            "failed_now": failed_now,
            "skipped_already_sent": skipped_already_sent,
        }

    query = (
        db.query(Team)
        .options(
            joinedload(Team.members).joinedload(TeamMember.student),
            joinedload(Team.email_logs),
            joinedload(Team.faculty_allocation),
        )
        .filter(Team.team_size.in_((2, 3, 4)))
        .order_by(Team.team_number.asc())
    )
    if limit_teams is not None and limit_teams > 0:
        query = query.limit(limit_teams)
    teams = query.all()

    skipped_already_sent = 0
    queued_count = 0
    seen_emails: set[str] = set()
    for team in teams:
        logs = ensure_team_email_logs(db, team, commit=False)
        members_by_id = {m.id: m for m in team.members}
        for log in logs:
            addr = (log.recipient_email or "").strip().lower()
            if not addr or not VALID_EMAIL_RE.match(addr):
                continue
            if log.status in ("SENT", "ACCEPTED", "DELIVERED"):
                skipped_already_sent += 1
                seen_emails.add(addr)
                continue
            if addr in seen_emails:
                skipped_already_sent += 1
                continue
            seen_emails.add(addr)
            recipient = members_by_id.get(log.team_member_id)
            if recipient is not None and not log.payload_json:
                log.payload_json = json.dumps(
                    {
                        "subject": log.subject or EMAIL_SUBJECT,
                        "text": build_team_confirmation_text(team, recipient),
                        "html": build_team_confirmation_html(team, recipient),
                    }
                )
            log.primary_provider = "GMAIL_API"
            log.status = "PENDING"
            log.next_retry_at = None
            queued_count += 1

    db.commit()
    if queued_count > 0:
        _trigger_background_email_queue()

    return {
        "teams_processed": len(teams),
        "sent_now": 0,
        "failed_now": 0,
        "skipped_already_sent": skipped_already_sent,
    }


def preview_bulk_student_emails(db: Session) -> dict:
    """Compute pre-send recipient breakdown across all registered 2P/3P/4P team members."""
    members = (
        db.query(TeamMember)
        .join(Team, Team.id == TeamMember.team_id)
        .options(joinedload(TeamMember.student))
        .filter(Team.team_size.in_((2, 3, 4)))
        .all()
    )
    total_registered_students = len(members)
    seen_emails: set[str] = set()
    duplicate_addresses = 0
    missing_addresses = 0
    valid_by_email: list[str] = []

    for m in members:
        addr = _resolve_member_email(m)
        if not addr or not VALID_EMAIL_RE.match(addr):
            missing_addresses += 1
            continue
        if addr in seen_emails:
            duplicate_addresses += 1
            continue
        seen_emails.add(addr)
        valid_by_email.append(addr)

    sent_emails = {
        (row[0] or "").strip().lower()
        for row in db.query(EmailLog.recipient_email)
        .filter(
            EmailLog.notification_type == "TEAM_REGISTRATION",
            EmailLog.status.in_(("SENT", "ACCEPTED", "DELIVERED")),
        )
        .all()
        if row[0]
    }
    already_sent_count = sum(1 for addr in valid_by_email if addr in sent_emails)
    eligible_recipients = len(valid_by_email) - already_sent_count

    team_member_emails: dict[int, list[str]] = {}
    for m in members:
        addr = _resolve_member_email(m)
        if addr and VALID_EMAIL_RE.match(addr):
            team_member_emails.setdefault(m.team_id, []).append(addr)

    fully_notified_teams = 0
    partially_notified_teams = 0
    for addrs in team_member_emails.values():
        sent_in_team = sum(1 for a in addrs if a in sent_emails)
        if sent_in_team >= len(addrs) and len(addrs) > 0:
            fully_notified_teams += 1
        elif sent_in_team > 0:
            partially_notified_teams += 1

    return {
        "total_registered_students": total_registered_students,
        "valid_email_addresses": len(valid_by_email),
        "duplicate_addresses": duplicate_addresses,
        "missing_addresses": missing_addresses,
        "already_sent_count": already_sent_count,
        "eligible_recipients": eligible_recipients,
        "fully_notified_teams": fully_notified_teams,
        "partially_notified_teams": partially_notified_teams,
    }


def resend_single_email_log(
    db: Session,
    log_id: int,
    send_fn: Callable[[EmailMessage], None] | None = None,
) -> EmailLog:
    """Retry/resend a single EmailLog entry via Resend HTTPS API."""
    log = (
        db.query(EmailLog)
        .options(joinedload(EmailLog.team).joinedload(Team.members))
        .filter(EmailLog.id == log_id)
        .first()
    )
    if log is None:
        raise ValueError(f"Email log {log_id} not found.")
    if log.team is None:
        raise ValueError("Associated team record no longer exists.")
    if log.status == "SENDING":
        raise RuntimeError("Email is already being processed.")

    eff = get_effective_email_config(db)
    from_email = eff.get("from_email") or "noreply@college.edu"
    from_name = eff.get("from_name") or "Assignment Team Registration Portal"
    from_header = formataddr((from_name, from_email))

    members_by_id = {m.id: m for m in log.team.members}
    members_by_email = {
        m.email.strip().lower(): m for m in log.team.members if (m.email or "").strip()
    }
    recipient = members_by_id.get(log.team_member_id) or members_by_email.get(
        log.recipient_email.lower()
    )
    if recipient is None:
        raise ValueError("Associated team member record not found.")

    addr = (log.recipient_email or "").strip()
    if not VALID_EMAIL_RE.match(addr):
        try:
            log.primary_provider = "RESEND"
            log.fallback_provider = None
            log.status = "FAILED"
            log.attempts += 1
            log.error_message = "Invalid recipient email address."
            db.commit()
            db.refresh(log)
        except SQLAlchemyError:
            logger.exception("Database error recording invalid recipient on email_log %s", log_id)
            db.rollback()
            raise
        return log

    try:
        log.primary_provider = "RESEND"
        log.fallback_provider = None
        log.status = "SENDING"
        db.commit()
    except SQLAlchemyError:
        logger.exception("Database error marking email_log %s as SENDING", log_id)
        db.rollback()
        raise

    if log.payload_json:
        try:
            data = json.loads(log.payload_json)
            msg = EmailMessage()
            msg["Subject"] = data.get("subject") or log.subject
            msg["From"] = from_header
            msg["To"] = addr
            msg.set_content(data.get("text") or "")
            if data.get("html"):
                msg.add_alternative(data["html"], subtype="html")
        except Exception:
            msg = build_individual_email_message(log.team, recipient, from_header)
    else:
        msg = build_individual_email_message(log.team, recipient, from_header)
    try:
        provider_used, provider_msg_id = _dispatch_via_resend(
            msg, eff, send_fn=send_fn
        )
    except Exception as exc:
        try:
            log.status = "FAILED"
            log.attempts += 1
            log.error_message = str(exc)[:500]
            db.commit()
            db.refresh(log)
        except SQLAlchemyError:
            logger.exception("Database error recording failure on email_log %s", log_id)
            db.rollback()
            raise
        return log

    try:
        log.status = "ACCEPTED"
        log.provider_used = provider_used
        if provider_msg_id:
            log.provider_message_id = provider_msg_id
        log.attempts += 1
        log.error_message = None
        log.sent_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(log)
    except SQLAlchemyError:
        logger.exception("Database error recording acceptance on email_log %s", log_id)
        db.rollback()
        raise
    return log


def verify_resend_webhook_signature(
    raw_body: bytes,
    headers: dict[str, str],
    *,
    tolerance_seconds: int = 300,
) -> tuple[bool, str | None]:
    """Verify Resend (Svix) webhook signature using RESEND_WEBHOOK_SECRET."""
    secret = (
        os.getenv("RESEND_WEBHOOK_SECRET") or settings.RESEND_WEBHOOK_SECRET or ""
    ).strip()
    if not secret:
        return False, "Webhook signing secret is not configured."

    lower_headers = {k.lower(): v for k, v in headers.items()}
    svix_id = (lower_headers.get("svix-id") or "").strip()
    svix_timestamp = (lower_headers.get("svix-timestamp") or "").strip()
    svix_signature = (lower_headers.get("svix-signature") or "").strip()
    if not svix_id or not svix_timestamp or not svix_signature:
        return False, "Missing required Svix webhook signature headers."

    try:
        ts_int = int(svix_timestamp)
    except ValueError:
        return False, "Invalid Svix webhook timestamp."

    now_ts = int(datetime.now(timezone.utc).timestamp())
    if abs(now_ts - ts_int) > tolerance_seconds:
        return False, "Webhook timestamp outside allowed tolerance window."

    raw_secret = secret[6:] if secret.startswith("whsec_") else secret
    try:
        secret_bytes = base64.b64decode(raw_secret)
    except Exception:
        return False, "Invalid webhook signing secret format."

    signed_content = f"{svix_id}.{svix_timestamp}.{raw_body.decode('utf-8')}".encode("utf-8")
    expected_sig = base64.b64encode(
        hmac.new(secret_bytes, signed_content, hashlib.sha256).digest()
    ).decode("ascii")

    for part in svix_signature.split():
        if "," not in part:
            continue
        version, sig_val = part.split(",", 1)
        if version == "v1" and hmac.compare_digest(expected_sig, sig_val.strip()):
            return True, None

    return False, "Invalid webhook signature."


def _parse_event_timestamp(raw_ts: str | None) -> datetime:
    if raw_ts:
        try:
            return datetime.fromisoformat(str(raw_ts).replace("Z", "+00:00"))
        except ValueError:
            pass
    return datetime.now(timezone.utc)


def process_resend_webhook_event(
    db: Session, payload: dict, *, svix_id: str | None = None
) -> dict:
    """Update EmailLog delivery status from verified Resend webhook events with full audit & idempotency."""
    event_type = str(payload.get("type") or "").strip().lower()
    data = payload.get("data") or {}
    email_id = str(data.get("email_id") or "").strip()
    event_ts = _parse_event_timestamp(payload.get("created_at"))

    if svix_id:
        existing_evt = (
            db.query(EmailWebhookEvent)
            .filter(EmailWebhookEvent.svix_id == svix_id)
            .first()
        )
        if existing_evt is not None:
            return {
                "ok": True,
                "updated": False,
                "duplicate": True,
                "log_id": existing_evt.email_log_id,
            }

    log = (
        db.query(EmailLog)
        .filter(EmailLog.provider_message_id == email_id)
        .first()
        if email_id
        else None
    )

    evt_row = EmailWebhookEvent(
        svix_id=svix_id,
        event_type=event_type or "unknown",
        resend_email_id=email_id or None,
        email_log_id=log.id if log is not None else None,
        payload_json=json.dumps(payload, default=str)[:8000],
        event_timestamp=event_ts,
    )
    db.add(evt_row)

    if not email_id:
        db.commit()
        return {"ok": True, "updated": False, "reason": "missing email_id"}

    if log is None:
        db.commit()
        return {"ok": True, "updated": False, "reason": "email_log_not_found"}

    # Duplicate webhook event prevention via Svix message ID on log
    if svix_id and log.last_webhook_event_id == svix_id:
        db.commit()
        return {
            "ok": True,
            "updated": False,
            "duplicate": True,
            "status": log.status,
            "log_id": log.id,
        }

    log.last_webhook_event_id = svix_id
    log.last_webhook_event_type = event_type
    log.last_webhook_at = event_ts

    if event_type == "email.sent":
        if log.status not in ("DELIVERED", "FAILED"):
            log.status = "SENT"
            log.error_message = None
        if log.sent_at is None:
            log.sent_at = event_ts
        db.commit()
        return {"ok": True, "updated": True, "status": log.status, "log_id": log.id}

    if event_type == "email.delivered":
        if log.status != "FAILED":
            log.status = "DELIVERED"
            log.error_message = None
        log.delivered_at = event_ts
        if log.sent_at is None:
            log.sent_at = event_ts
        db.commit()
        return {"ok": True, "updated": True, "status": log.status, "log_id": log.id}

    if event_type == "email.delivery_delayed":
        if log.status not in ("DELIVERED", "FAILED"):
            log.error_message = "Resend webhook: email.delivery_delayed (temporary delay)"
        db.commit()
        return {"ok": True, "updated": True, "status": log.status, "log_id": log.id}

    if event_type in ("email.bounced", "email.failed", "email.complained"):
        if event_type == "email.bounced":
            bounce_info = data.get("bounce") if isinstance(data.get("bounce"), dict) else {}
            reason = (bounce_info.get("message") or "").strip() if bounce_info else ""
            msg = f"Resend webhook: email.bounced ({reason})" if reason else "Resend webhook: email.bounced"
        elif event_type == "email.failed":
            failed_info = data.get("failed") if isinstance(data.get("failed"), dict) else {}
            reason = (failed_info.get("reason") or "").strip() if failed_info else ""
            msg = f"Resend webhook: email.failed ({reason})" if reason else "Resend webhook: email.failed"
        else:
            msg = "Resend webhook: email.complained (spam complaint)"
        log.status = "FAILED"
        log.error_message = msg[:500]
        db.commit()
        return {"ok": True, "updated": True, "status": "FAILED", "log_id": log.id}

    db.commit()
    return {"ok": True, "updated": False, "reason": f"ignored event {event_type}"}


def dispatch_team_confirmation_emails_background(team_id: int) -> None:
    """Trigger team confirmation email dispatch asynchronously without blocking the HTTP response."""
    if not _parse_bool_env("EMAIL_AUTO_SEND_ENABLED", settings.EMAIL_AUTO_SEND_ENABLED):
        return

    def _worker() -> None:
        db = SessionLocal()
        try:
            eff = get_effective_email_config(db)
            if not eff["resend_configured"]:
                return
            send_team_confirmation_emails(db, team_id)
        except Exception:
            logger.exception("Background email dispatch failed for team %s", team_id)
        finally:
            db.close()

    _EMAIL_EXECUTOR.submit(_worker)


def dispatch_faculty_allocation_emails_background(
    team_id: int, faculty_name: str
) -> None:
    """Send non-blocking faculty guide allocation notification to all team members."""
    if not _parse_bool_env("EMAIL_AUTO_SEND_ENABLED", settings.EMAIL_AUTO_SEND_ENABLED):
        return

    def _worker() -> None:
        db = SessionLocal()
        try:
            eff = get_effective_email_config(db)
            if not eff["resend_configured"]:
                return
            team = (
                db.query(Team)
                .options(joinedload(Team.members))
                .filter(Team.id == team_id)
                .first()
            )
            if team is None:
                return
            from_email = eff.get("from_email") or "noreply@college.edu"
            from_name = eff.get("from_name") or "Assignment Team Registration Portal"
            from_header = formataddr((from_name, from_email))
            subject = f"Faculty Guide Allocated - {team.team_number}"
            for member in sorted(team.members, key=lambda m: m.member_order):
                addr = (member.email or "").strip().lower()
                if not VALID_EMAIL_RE.match(addr):
                    continue
                msg = EmailMessage()
                msg["Subject"] = subject
                msg["From"] = from_header
                msg["To"] = addr
                msg.set_content(
                    f"Dear {member.student_name},\n\n"
                    f"Your team ({team.team_number}) has been allocated Faculty Guide: {faculty_name}.\n\n"
                    "Regards,\nAssignment Team Registration Portal\nCollege Administration\n"
                )
                try:
                    _dispatch_via_resend(msg, eff)
                except Exception:
                    logger.warning(
                        "Faculty allocation email failed for %s (team %s)",
                        addr,
                        team.team_number,
                    )
        except Exception:
            logger.exception("Background faculty allocation email failed for team %s", team_id)
        finally:
            db.close()

    _EMAIL_EXECUTOR.submit(_worker)


def _build_approved_email_content(
    team: Team,
    member: TeamMember,
    faculty_name: str,
    event_name: str,
    org_name: str,
) -> tuple[str, str, str]:
    members_sorted = sorted(team.members, key=lambda m: m.member_order)
    leader = next((m for m in members_sorted if m.is_leader), members_sorted[0] if members_sorted else member)
    leader_name = leader.student_name if leader else member.student_name
    member_lines_text = "\n".join(
        f"- {m.student_name} ({m.registration_number})" for m in members_sorted
    )
    member_items_html = "".join(
        f"<li>{html.escape(m.student_name)} (<code>{html.escape(m.registration_number)}</code>)</li>"
        for m in members_sorted
    )
    subject = f"Congratulations! Your Team Has Been Approved – {event_name}"
    text_body = (
        f"Dear {member.student_name},\n\n"
        "Congratulations!\n\n"
        f"We are pleased to inform you that your team has been APPROVED by the faculty for {event_name}.\n\n"
        "YOUR TEAM DETAILS\n\n"
        f"Team Name: {team.team_number}\n"
        f"Team ID: {team.team_number}\n"
        f"Team Leader: {leader_name}\n"
        "Team Members:\n"
        f"{member_lines_text}\n\n"
        f"Registration ID: {member.registration_number}\n\n"
        "APPROVAL STATUS: APPROVED\n\n"
        "Your team is officially approved to participate.\n\n"
        "Please stay connected with the organizing team for further announcements, instructions, schedules, and updates.\n\n"
        "We wish your team all the best!\n\n"
        "Regards,\n"
        f"{org_name}\n"
        "RGMCET\n"
    )
    html_body = (
        f"<div style='font-family:Arial,sans-serif;color:#0f172a;line-height:1.6'>"
        f"<p>Dear <strong>{html.escape(member.student_name)}</strong>,</p>"
        f"<p><strong>Congratulations!</strong></p>"
        f"<p>We are pleased to inform you that your team has been <strong style='color:#047857'>APPROVED</strong> by the faculty ({html.escape(faculty_name)}) for <strong>{html.escape(event_name)}</strong>.</p>"
        f"<div style='background:#f8fafc;border:1px solid #cbd5e1;border-radius:8px;padding:14px;margin:14px 0'>"
        f"<p style='margin:0 0 8px 0;font-weight:bold'>YOUR TEAM DETAILS</p>"
        f"<p style='margin:4px 0'><strong>Team Name:</strong> {html.escape(team.team_number)}</p>"
        f"<p style='margin:4px 0'><strong>Team ID:</strong> {html.escape(team.team_number)}</p>"
        f"<p style='margin:4px 0'><strong>Team Leader:</strong> {html.escape(leader_name)}</p>"
        f"<p style='margin:6px 0 4px 0'><strong>Team Members:</strong></p><ul style='margin:4px 0 8px 18px'>{member_items_html}</ul>"
        f"<p style='margin:4px 0'><strong>Registration ID:</strong> {html.escape(member.registration_number)}</p>"
        f"<p style='margin:8px 0 0 0'><strong>APPROVAL STATUS:</strong> <span style='color:#047857;font-weight:bold'>APPROVED</span></p>"
        f"</div>"
        f"<p>Your team is officially approved to participate.</p>"
        f"<p>Please stay connected with the organizing team for further announcements, instructions, schedules, and updates.</p>"
        f"<p>We wish your team all the best!</p>"
        f"<p>Regards,<br/><strong>{html.escape(org_name)}</strong><br/>RGMCET</p>"
        f"</div>"
    )
    return subject, text_body, html_body


def _build_rejected_email_content(
    team: Team,
    member: TeamMember,
    faculty_name: str,
    rejection_reason: str,
    event_name: str,
    org_name: str,
) -> tuple[str, str, str]:
    members_sorted = sorted(team.members, key=lambda m: m.member_order)
    leader = next((m for m in members_sorted if m.is_leader), members_sorted[0] if members_sorted else member)
    leader_name = leader.student_name if leader else member.student_name
    member_lines_text = "\n".join(
        f"- {m.student_name} ({m.registration_number})" for m in members_sorted
    )
    member_items_html = "".join(
        f"<li>{html.escape(m.student_name)} (<code>{html.escape(m.registration_number)}</code>)</li>"
        for m in members_sorted
    )
    cleaned_reason = (rejection_reason or "").strip() or "No reason provided."
    subject = f"Update on Your Team Registration – {event_name}"
    text_body = (
        f"Dear {member.student_name},\n\n"
        f"Thank you for registering for {event_name}.\n\n"
        "After reviewing your team registration, we regret to inform you that your team has NOT BEEN APPROVED by the faculty.\n\n"
        "YOUR TEAM DETAILS\n\n"
        f"Team Name: {team.team_number}\n"
        f"Team ID: {team.team_number}\n"
        f"Team Leader: {leader_name}\n"
        "Team Members:\n"
        f"{member_lines_text}\n\n"
        "REGISTRATION STATUS: REJECTED\n\n"
        "FACULTY REJECTION REASON:\n\n"
        f"{cleaned_reason}\n\n"
        "We request you to review the reason mentioned above.\n\n"
        "Thank you for your interest and participation.\n\n"
        "Regards,\n"
        f"{org_name}\n"
        "RGMCET\n"
    )
    html_body = (
        f"<div style='font-family:Arial,sans-serif;color:#0f172a;line-height:1.6'>"
        f"<p>Dear <strong>{html.escape(member.student_name)}</strong>,</p>"
        f"<p>Thank you for registering for <strong>{html.escape(event_name)}</strong>.</p>"
        f"<p>After reviewing your team registration, we regret to inform you that your team has <strong style='color:#b91c1c'>NOT BEEN APPROVED</strong> by the faculty ({html.escape(faculty_name)}).</p>"
        f"<div style='background:#f8fafc;border:1px solid #cbd5e1;border-radius:8px;padding:14px;margin:14px 0'>"
        f"<p style='margin:0 0 8px 0;font-weight:bold'>YOUR TEAM DETAILS</p>"
        f"<p style='margin:4px 0'><strong>Team Name:</strong> {html.escape(team.team_number)}</p>"
        f"<p style='margin:4px 0'><strong>Team ID:</strong> {html.escape(team.team_number)}</p>"
        f"<p style='margin:4px 0'><strong>Team Leader:</strong> {html.escape(leader_name)}</p>"
        f"<p style='margin:6px 0 4px 0'><strong>Team Members:</strong></p><ul style='margin:4px 0 8px 18px'>{member_items_html}</ul>"
        f"<p style='margin:8px 0 0 0'><strong>REGISTRATION STATUS:</strong> <span style='color:#b91c1c;font-weight:bold'>REJECTED</span></p>"
        f"</div>"
        f"<div style='background:#fef2f2;border:1px solid #fecaca;border-radius:8px;padding:12px;margin:14px 0'>"
        f"<p style='margin:0 0 6px 0;font-weight:bold;color:#991b1b'>FACULTY REJECTION REASON:</p>"
        f"<p style='margin:0;color:#7f1d1d'>{html.escape(cleaned_reason)}</p>"
        f"</div>"
        f"<p>We request you to review the reason mentioned above.</p>"
        f"<p>Thank you for your interest and participation.</p>"
        f"<p>Regards,<br/><strong>{html.escape(org_name)}</strong><br/>RGMCET</p>"
        f"</div>"
    )
    return subject, text_body, html_body


def enqueue_team_approval_emails(
    db: Session,
    team: Team,
    faculty_name: str,
    approval_status: str,
    rejection_reason: str | None = None,
) -> list[EmailLog]:
    """Create idempotent PostgreSQL-queued EmailLog entries for every member of a team."""
    decision = "APPROVED" if approval_status == "APPROVED" else "REJECTED"
    notification_type = f"TEAM_{decision}"
    event_name = (os.getenv("EVENT_NAME") or settings.EVENT_NAME or "Assignment Team Registration").strip()
    org_name = (os.getenv("ORGANIZING_TEAM_NAME") or settings.ORGANIZING_TEAM_NAME or "Department of CSE").strip()
    alloc_ver = int(getattr(team, "allocation_version", 1) or 1)

    created_or_existing: list[EmailLog] = []
    for member in sorted(team.members, key=lambda m: m.member_order):
        addr = _resolve_member_email(member)
        if not VALID_EMAIL_RE.match(addr):
            continue
        idem_key = f"{notification_type}:team:{team.id}:ver:{alloc_ver}:member:{member.id}"
        existing = (
            db.query(EmailLog)
            .filter(EmailLog.idempotency_key == idem_key)
            .first()
        )
        if existing is not None:
            created_or_existing.append(existing)
            continue

        if decision == "APPROVED":
            subject, text_body, html_body = _build_approved_email_content(
                team, member, faculty_name, event_name, org_name
            )
        else:
            subject, text_body, html_body = _build_rejected_email_content(
                team, member, faculty_name, rejection_reason or "", event_name, org_name
            )

        log = EmailLog(
            team_id=team.id,
            team_member_id=member.id,
            student_id=member.student_id,
            notification_type=notification_type,
            approval_decision=decision,
            idempotency_key=idem_key,
            recipient_name=member.student_name,
            recipient_email=addr,
            subject=subject[:255],
            payload_json=json.dumps({"subject": subject, "text": text_body, "html": html_body}),
            primary_provider="RESEND",
            fallback_provider=None,
            status="PENDING",
            attempts=0,
            max_attempts=int(settings.EMAIL_MAX_RETRIES or 5),
        )
        db.add(log)
        created_or_existing.append(log)

    db.commit()
    return created_or_existing


def process_pending_email_queue(
    batch_size: int = 25,
    send_fn: Callable[[EmailMessage], None] | None = None,
    notification_types: tuple[str, ...] | list[str] | None = None,
) -> dict:
    """Process due PENDING email jobs from PostgreSQL with controlled concurrency and exponential backoff."""
    if send_fn is None:
        recover_stale_email_jobs()
    db = SessionLocal()
    sent_count = 0
    failed_count = 0
    requeued_count = 0
    try:
        eff = get_effective_email_config(db)
        if send_fn is None and not eff["resend_configured"]:
            return {"processed": 0, "sent": 0, "requeued": 0, "failed": 0}

        now = datetime.now(timezone.utc)
        q = db.query(EmailLog).filter(
            EmailLog.status == "PENDING",
            EmailLog.payload_json.isnot(None),
            (EmailLog.next_retry_at.is_(None)) | (EmailLog.next_retry_at <= now),
        )
        if notification_types:
            q = q.filter(EmailLog.notification_type.in_(list(notification_types)))
        due_logs = (
            q.order_by(EmailLog.created_at.asc(), EmailLog.id.asc())
            .limit(batch_size)
            .all()
        )
        if not due_logs:
            return {"processed": 0, "sent": 0, "requeued": 0, "failed": 0}

        claimed_ids: list[int] = []
        for log in due_logs:
            log.status = "SENDING"
            claimed_ids.append(log.id)
        db.commit()

        from_email = eff.get("from_email") or "noreply@college.edu"
        from_name = eff.get("from_name") or "Assignment Team Registration Portal"
        from_header = formataddr((from_name, from_email))

        for log_id in claimed_ids:
            row = db.query(EmailLog).filter(EmailLog.id == log_id).first()
            if row is None:
                continue
            try:
                data = json.loads(row.payload_json or "{}")
                msg = EmailMessage()
                msg["Subject"] = data.get("subject") or row.subject
                msg["From"] = from_header
                msg["To"] = row.recipient_email
                msg.set_content(data.get("text") or "")
                if data.get("html"):
                    msg.add_alternative(data["html"], subtype="html")

                if send_fn is not None:
                    send_fn(msg)
                    _prov, provider_msg_id = "GMAIL_API", None
                else:
                    _prov, provider_msg_id = _dispatch_via_resend(msg, eff)

                row.attempts += 1
                row.provider_used = _prov or "GMAIL_API"
                if provider_msg_id:
                    row.provider_message_id = str(provider_msg_id)[:120]
                row.status = "SENT"
                row.sent_at = datetime.now(timezone.utc)
                row.error_message = None
                row.next_retry_at = None
                db.commit()
                sent_count += 1
            except Exception as exc:
                err_str = str(exc)[:500]
                lower_err = err_str.lower()
                if "quota" in lower_err or "daily" in lower_err or "limit exceeded" in lower_err:
                    row.status = "PENDING"
                    row.error_message = err_str
                    row.next_retry_at = datetime.now(timezone.utc) + timedelta(minutes=15)
                    db.query(EmailLog).filter(
                        EmailLog.id.in_(claimed_ids),
                        EmailLog.status == "SENDING",
                    ).update(
                        {EmailLog.status: "PENDING", EmailLog.next_retry_at: None},
                        synchronize_session=False,
                    )
                    db.commit()
                    pause_email_queue(err_str)
                    requeued_count += 1
                    break
                row.attempts += 1
                max_att = int(row.max_attempts or settings.EMAIL_MAX_RETRIES or 5)
                row.error_message = err_str
                if row.attempts >= max_att:
                    row.status = "FAILED"
                    row.next_retry_at = None
                    failed_count += 1
                else:
                    backoff_sec = min(15 * (2 ** (row.attempts - 1)), 900)
                    row.status = "PENDING"
                    row.next_retry_at = datetime.now(timezone.utc) + timedelta(seconds=backoff_sec)
                    requeued_count += 1
                db.commit()
                # Brief pacing between sends to respect Gmail API per-second limits
                time.sleep(0.15)
        return {
            "processed": len(claimed_ids),
            "sent": sent_count,
            "requeued": requeued_count,
            "failed": failed_count,
        }
    finally:
        db.close()


def recover_stale_email_jobs() -> int:
    """Reset stale SENDING jobs back to PENDING after a server restart."""
    db = SessionLocal()
    try:
        stale_cutoff = datetime.now(timezone.utc) - timedelta(minutes=5)
        stale = (
            db.query(EmailLog)
            .filter(EmailLog.status == "SENDING", EmailLog.updated_at <= stale_cutoff)
            .all()
        )
        for row in stale:
            row.status = "PENDING"
            row.next_retry_at = None
        if stale:
            db.commit()
        return len(stale)
    except Exception:
        db.rollback()
        return 0
    finally:
        db.close()


def dispatch_team_approval_emails_background(
    team_id: int,
    faculty_name: str,
    approval_status: str,
    rejection_reason: str | None = None,
) -> None:
    """Queue idempotent Resend notification emails in PostgreSQL and dispatch asynchronously."""
    if not _parse_bool_env("EMAIL_AUTO_SEND_ENABLED", settings.EMAIL_AUTO_SEND_ENABLED):
        return

    def _worker() -> None:
        db = SessionLocal()
        try:
            team = (
                db.query(Team)
                .options(joinedload(Team.members).joinedload(TeamMember.student))
                .filter(Team.id == team_id)
                .first()
            )
            if team is None:
                return
            enqueue_team_approval_emails(
                db,
                team,
                faculty_name,
                approval_status,
                rejection_reason,
            )
        except Exception:
            logger.exception("Failed to enqueue approval email for team %s", team_id)
            return
        finally:
            db.close()

        try:
            process_pending_email_queue(batch_size=25)
        except Exception:
            logger.exception("Background approval email queue worker failed for team %s", team_id)

    _EMAIL_EXECUTOR.submit(_worker)



def dispatch_project_title_review_emails_background(
    team_id: int,
    faculty_name: str,
    title_text: str,
    review_status: str,
    rejection_reason: str | None = None,
    faculty_suggestions: str | None = None,
) -> None:
    """Send non-blocking Resend emails to all team members after faculty title review."""
    if not _parse_bool_env("EMAIL_AUTO_SEND_ENABLED", settings.EMAIL_AUTO_SEND_ENABLED):
        return

    def _worker() -> None:
        db = SessionLocal()
        try:
            eff = get_effective_email_config(db)
            if not eff["resend_configured"]:
                return
            team = (
                db.query(Team)
                .options(joinedload(Team.members))
                .filter(Team.id == team_id)
                .first()
            )
            if team is None:
                return
            from_email = eff.get("from_email") or "noreply@college.edu"
            from_name = eff.get("from_name") or "Assignment Team Registration Portal"
            from_header = formataddr((from_name, from_email))
            status_word = "Approved" if review_status == "APPROVED" else "Rejected"
            subject = f"Team {team.team_number} Project Title {status_word}"
            feedback_lines = ""
            if review_status == "REJECTED":
                feedback_lines = (
                    f"\nRejection Reason: {rejection_reason or ''}\n"
                    f"Faculty Suggestions: {faculty_suggestions or ''}\n"
                )
            for member in sorted(team.members, key=lambda m: m.member_order):
                addr = (member.email or "").strip().lower()
                if not VALID_EMAIL_RE.match(addr):
                    continue
                msg = EmailMessage()
                msg["Subject"] = subject
                msg["From"] = from_header
                msg["To"] = addr
                msg.set_content(
                    f"Dear {member.student_name},\n\n"
                    f"Your team ({team.team_number}) project title \"{title_text}\" has been {status_word.lower()} by Faculty: {faculty_name}.\n"
                    f"Review Status: {review_status}\n"
                    f"{feedback_lines}\n"
                    "Regards,\nAssignment Team Registration Portal\nCollege Administration\n"
                )
                try:
                    _dispatch_via_resend(msg, eff)
                except Exception:
                    logger.warning(
                        "Project title review email failed for %s (team %s)",
                        addr,
                        team.team_number,
                    )
        except Exception:
            logger.exception("Background project title email failed for team %s", team_id)
        finally:
            db.close()

    _EMAIL_EXECUTOR.submit(_worker)


def _resolve_faculty_email(db: Session, faculty) -> str:
    """Resolve a valid email address for a Faculty record, checking Faculty.email and FacultyAccount.username."""
    from app.models import FacultyAccount

    direct = (getattr(faculty, "email", None) or "").strip().lower()
    if VALID_EMAIL_RE.match(direct):
        return direct
    acc = (
        db.query(FacultyAccount.username)
        .filter(FacultyAccount.faculty_id == faculty.id)
        .first()
    )
    if acc and acc[0]:
        candidate = str(acc[0]).strip().lower()
        if VALID_EMAIL_RE.match(candidate):
            return candidate
    return ""


def _team_members_template_rows(team: Team) -> list[dict]:
    return [
        {
            "registration_number": m.registration_number,
            "student_name": m.student_name,
            "section": m.section,
        }
        for m in sorted(team.members, key=lambda item: item.member_order)
    ]


def _enqueue_outbox_job(
    db: Session,
    *,
    idempotency_key: str,
    notification_type: str,
    recipient_role: str,
    recipient_name: str,
    recipient_email: str,
    subject: str,
    text_body: str,
    html_body: str,
    team_id: int | None = None,
    team_member_id: int | None = None,
    student_id: int | None = None,
    faculty_id: int | None = None,
    academic_year: str | None = None,
    team_size: int | None = None,
    event_id: str | None = None,
    approval_decision: str | None = None,
) -> EmailLog | None:
    addr = (recipient_email or "").strip().lower()
    if not VALID_EMAIL_RE.match(addr):
        return None
    existing = (
        db.query(EmailLog)
        .filter(EmailLog.idempotency_key == idempotency_key)
        .first()
    )
    if existing is not None:
        return existing

    log = EmailLog(
        team_id=team_id,
        team_member_id=team_member_id,
        student_id=student_id,
        faculty_id=faculty_id,
        recipient_role=recipient_role,
        academic_year=academic_year,
        team_size=team_size,
        event_id=event_id,
        notification_type=notification_type,
        approval_decision=approval_decision,
        idempotency_key=idempotency_key,
        recipient_name=(recipient_name or "")[:150] or addr[:150],
        recipient_email=addr[:255],
        subject=(subject or "")[:255],
        payload_json=json.dumps({"subject": subject, "text": text_body, "html": html_body}),
        primary_provider="GMAIL_API",
        fallback_provider=None,
        status="PENDING",
        attempts=0,
        max_attempts=max(1, int(settings.EMAIL_MAX_RETRIES or 5)),
    )
    db.add(log)
    return log


def enqueue_faculty_request_notifications(
    db: Session,
    *,
    team: Team,
    faculty,
    academic_year: str,
    previous_faculty=None,
    submitted_at: datetime | None = None,
) -> list[EmailLog]:
    """Persist Event 1 (New Request) or Event 4 (Guide Changed) EmailLog jobs inside the active DB transaction."""
    from app.services.email_templates import (
        build_faculty_guide_changed_student_email,
        build_faculty_request_received_email,
        build_faculty_request_withdrawn_email,
        build_student_request_pending_email,
    )

    alloc_ver = int(getattr(team, "allocation_version", 1) or 1)
    members_sorted = sorted(team.members, key=lambda m: m.member_order)
    leader = next((m for m in members_sorted if m.is_leader), members_sorted[0] if members_sorted else None)
    leader_name = leader.student_name if leader else "Team Leader"
    members_rows = _team_members_template_rows(team)
    is_change = previous_faculty is not None and previous_faculty.id != faculty.id
    event_id = f"faculty_req:team:{team.id}:ver:{alloc_ver}:fac:{faculty.id}"
    queued: list[EmailLog] = []

    fac_email = _resolve_faculty_email(db, faculty)
    if fac_email:
        subj, txt, htm = build_faculty_request_received_email(
            faculty_name=faculty.name,
            team_number=team.team_number,
            academic_year=academic_year,
            leader_name=leader_name,
            team_size=team.team_size,
            submitted_at=submitted_at,
            members=members_rows,
        )
        job = _enqueue_outbox_job(
            db,
            idempotency_key=f"FACULTY_REQUEST_RECEIVED:team:{team.id}:ver:{alloc_ver}:fac:{faculty.id}",
            notification_type="FACULTY_REQUEST_RECEIVED",
            recipient_role="FACULTY",
            recipient_name=faculty.name,
            recipient_email=fac_email,
            subject=subj,
            text_body=txt,
            html_body=htm,
            team_id=team.id,
            faculty_id=faculty.id,
            academic_year=academic_year,
            team_size=team.team_size,
            event_id=event_id,
            approval_decision="PENDING",
        )
        if job is not None:
            queued.append(job)

    for member in members_sorted:
        addr = _resolve_member_email(member)
        if not VALID_EMAIL_RE.match(addr):
            continue
        if is_change:
            subj, txt, htm = build_faculty_guide_changed_student_email(
                student_name=member.student_name,
                team_number=team.team_number,
                previous_faculty_name=previous_faculty.name,
                new_faculty_name=faculty.name,
                updated_at=submitted_at,
            )
            ntype = "FACULTY_GUIDE_CHANGED"
        else:
            subj, txt, htm = build_student_request_pending_email(
                student_name=member.student_name,
                team_number=team.team_number,
                academic_year=academic_year,
                leader_name=leader_name,
                team_size=team.team_size,
                faculty_name=faculty.name,
                faculty_designation=getattr(faculty, "designation", None) or "Faculty",
                submitted_at=submitted_at,
            )
            ntype = "STUDENT_REQUEST_PENDING"
        job = _enqueue_outbox_job(
            db,
            idempotency_key=f"{ntype}:team:{team.id}:ver:{alloc_ver}:member:{member.id}",
            notification_type=ntype,
            recipient_role="STUDENT",
            recipient_name=member.student_name,
            recipient_email=addr,
            subject=subj,
            text_body=txt,
            html_body=htm,
            team_id=team.id,
            team_member_id=member.id,
            student_id=member.student_id,
            faculty_id=faculty.id,
            academic_year=academic_year,
            team_size=team.team_size,
            event_id=event_id,
            approval_decision="PENDING",
        )
        if job is not None:
            queued.append(job)

    if is_change:
        prev_email = _resolve_faculty_email(db, previous_faculty)
        if prev_email:
            subj, txt, htm = build_faculty_request_withdrawn_email(
                faculty_name=previous_faculty.name,
                team_number=team.team_number,
                academic_year=academic_year,
                updated_at=submitted_at,
            )
            job = _enqueue_outbox_job(
                db,
                idempotency_key=f"REQUEST_WITHDRAWN:team:{team.id}:ver:{alloc_ver}:prev:{previous_faculty.id}",
                notification_type="REQUEST_WITHDRAWN",
                recipient_role="FACULTY",
                recipient_name=previous_faculty.name,
                recipient_email=prev_email,
                subject=subj,
                text_body=txt,
                html_body=htm,
                team_id=team.id,
                faculty_id=previous_faculty.id,
                academic_year=academic_year,
                team_size=team.team_size,
                event_id=event_id,
                approval_decision="WITHDRAWN",
            )
            if job is not None:
                queued.append(job)

    return queued


def _collect_final_acceptance_groups(db: Session) -> tuple[list[Team], dict[tuple[int, str], tuple[object, list[Team]]]]:
    """Load all finally-accepted teams and group them by (faculty.id, academic_year)."""
    from app.models import Faculty, FacultyTeamAllocation
    from app.services.faculty_service import resolve_team_academic_year

    teams = (
        db.query(Team)
        .options(
            joinedload(Team.members).joinedload(TeamMember.student),
            joinedload(Team.leader),
        )
        .filter(Team.is_final_accepted.is_(True))
        .order_by(Team.id.asc())
        .all()
    )
    if not teams:
        return [], {}

    team_ids = [t.id for t in teams]
    approved_allocs = (
        db.query(FacultyTeamAllocation)
        .filter(FacultyTeamAllocation.team_id.in_(team_ids))
        .all()
    )
    alloc_fac_by_team = {a.team_id: a.faculty_id for a in approved_allocs}
    fac_ids = {
        fid
        for fid in (
            *(t.final_accepted_by for t in teams),
            *(alloc_fac_by_team.get(t.id) for t in teams),
        )
        if fid is not None
    }
    fac_map = (
        {f.id: f for f in db.query(Faculty).filter(Faculty.id.in_(fac_ids)).all()}
        if fac_ids
        else {}
    )

    groups: dict[tuple[int, str], tuple[object, list[Team]]] = {}
    for team in teams:
        fac_id = team.final_accepted_by or alloc_fac_by_team.get(team.id)
        fac = fac_map.get(fac_id) if fac_id else None
        if fac is None:
            continue
        yr_label, is_known_yr, _ = resolve_team_academic_year(team.team_number)
        if not is_known_yr:
            yr_label = "Second Year" if (team.team_number or "").upper().startswith("25") else "Third Year"
        key = (fac.id, yr_label)
        if key not in groups:
            groups[key] = (fac, [])
        groups[key][1].append(team)
    return teams, groups


def preview_missing_final_acceptance_emails(db: Session) -> dict:
    """Count missing and pending final acceptance notifications for all finally-accepted teams."""
    teams, groups = _collect_final_acceptance_groups(db)
    expected_keys: list[tuple[str, str]] = []
    for (fac_id, yr_label), (fac, grp_teams) in groups.items():
        scope_slug = re.sub(r"[^a-z0-9]+", "_", yr_label.lower()).strip("_") or "all"
        fac_email = _resolve_faculty_email(db, fac)
        if fac_email:
            expected_keys.append((f"FINAL_FACULTY_ALLOCATION:fac:{fac_id}:scope:{scope_slug}", "FACULTY"))
        for team in grp_teams:
            alloc_ver = int(getattr(team, "allocation_version", 1) or 1)
            for member in sorted(team.members, key=lambda m: m.member_order):
                addr = _resolve_member_email(member)
                if VALID_EMAIL_RE.match(addr):
                    expected_keys.append(
                        (f"FINAL_STUDENT_ACCEPTANCE:team:{team.id}:ver:{alloc_ver}:member:{member.id}", "STUDENT")
                    )

    key_list = [k for k, _ in expected_keys]
    existing_by_key: dict[str, str] = {}
    if key_list:
        for row in (
            db.query(EmailLog.idempotency_key, EmailLog.status)
            .filter(EmailLog.idempotency_key.in_(key_list))
            .all()
        ):
            if row[0]:
                existing_by_key[row[0]] = (row[1] or "").upper()

    missing_student = 0
    missing_faculty = 0
    pending_existing = 0
    already_sent = 0
    for key, role in expected_keys:
        st = existing_by_key.get(key)
        if st is None:
            if role == "FACULTY":
                missing_faculty += 1
            else:
                missing_student += 1
        elif st in ("SENT", "ACCEPTED", "DELIVERED"):
            already_sent += 1
        else:
            pending_existing += 1

    return {
        "final_accepted_teams_count": len(teams),
        "missing_student_emails_count": missing_student,
        "missing_faculty_emails_count": missing_faculty,
        "pending_existing_count": pending_existing,
        "already_sent_count": already_sent,
        "total_to_process": missing_student + missing_faculty + pending_existing,
    }


def recover_missing_final_acceptance_emails(db: Session) -> dict:
    """Create missing final acceptance EmailLog jobs (idempotent) and trigger background Gmail dispatch."""
    teams, groups = _collect_final_acceptance_groups(db)
    preview = preview_missing_final_acceptance_emails(db)
    newly_created_student = 0
    newly_created_faculty = 0

    for (_fac_id, yr_label), (fac, grp_teams) in groups.items():
        latest_ts = max(
            (t.final_accepted_at for t in grp_teams if t.final_accepted_at is not None),
            default=fac.final_accepted_at,
        )
        jobs = enqueue_final_acceptance_notifications(
            db,
            faculty=fac,
            approved_teams=grp_teams,
            rejected_teams=[],
            finalization_scope=yr_label,
            final_accepted_at=latest_ts,
            year_resolver=lambda _t, _yr=yr_label: _yr,
        )
        for job in jobs:
            if job.id is None:
                if job.recipient_role == "FACULTY":
                    newly_created_faculty += 1
                else:
                    newly_created_student += 1

    db.commit()
    triggered = _trigger_background_email_queue(notification_types=AUTO_EVENT_NOTIFICATION_TYPES)
    return {
        "ok": True,
        "final_accepted_teams_count": len(teams),
        "queued_student_emails": newly_created_student,
        "queued_faculty_emails": newly_created_faculty,
        "pending_existing_count": preview["pending_existing_count"],
        "already_sent_count": preview["already_sent_count"],
        "queue_triggered": triggered,
        "message": (
            f"Queued {newly_created_student} missing student and {newly_created_faculty} missing faculty "
            f"final acceptance email(s); dispatching {newly_created_student + newly_created_faculty + preview['pending_existing_count']} pending job(s) in background."
        ),
    }


def _team_matches_academic_year(team_number: str | None, academic_year: str | None) -> bool:
    if not academic_year or not academic_year.strip():
        return True
    yr = academic_year.strip().lower()
    tn = (team_number or "").strip().upper()
    if "second" in yr or "25cse" in yr or yr == "ii year":
        return tn.startswith("25CSE")
    if "third" in yr or "24cse" in yr or yr == "iii year":
        return tn.startswith("24CSE")
    return True


def compute_email_coverage_stats(
    db: Session,
    *,
    notification_type: str | None = None,
    academic_year: str | None = None,
) -> dict:
    """Compute event-scoped, year-scoped student/faculty/team coverage and mutually exclusive job counts."""
    from sqlalchemy import func
    from app.models import Faculty

    coverage_event = (notification_type or "").strip().upper() or "TEAM_REGISTRATION"
    yr_filter = (academic_year or "").strip() or None

    # 1. Eligible teams & members in academic year scope (primary identity: student_id or member.id)
    members = (
        db.query(TeamMember, Team.team_number)
        .join(Team, Team.id == TeamMember.team_id)
        .options(joinedload(TeamMember.student))
        .filter(Team.team_size.in_((2, 3, 4)))
        .all()
    )

    eligible_student_keys: set[tuple[str, int]] = set()
    team_member_keys: dict[int, list[tuple[str, int]]] = {}
    team_numbers_in_scope: set[int] = set()
    valid_addr_set: set[str] = set()
    duplicate_addresses = 0
    missing_addresses = 0
    total_registered_students = 0

    for m, tnum in members:
        if not _team_matches_academic_year(tnum, yr_filter):
            continue
        total_registered_students += 1
        team_numbers_in_scope.add(m.team_id)
        addr = _resolve_member_email(m)
        if not addr or not VALID_EMAIL_RE.match(addr):
            missing_addresses += 1
            continue
        if addr in valid_addr_set:
            duplicate_addresses += 1
        else:
            valid_addr_set.add(addr)
        ident = ("S", int(m.student_id)) if m.student_id is not None else ("M", int(m.id))
        eligible_student_keys.add(ident)
        team_member_keys.setdefault(m.team_id, []).append(ident)

    # 2. Successful student notifications for the selected coverage_event ONLY
    sent_student_q = db.query(
        EmailLog.student_id,
        EmailLog.team_member_id,
        EmailLog.recipient_email,
        Team.team_number,
    ).outerjoin(Team, Team.id == EmailLog.team_id).filter(
        EmailLog.notification_type == coverage_event,
        EmailLog.recipient_role == "STUDENT",
        EmailLog.status.in_(("SENT", "ACCEPTED", "DELIVERED")),
    )
    notified_student_keys: set[tuple[str, int]] = set()
    # Map email -> member keys only for legacy logs missing student_id/team_member_id
    email_to_idents: dict[str, list[tuple[str, int]]] = {}
    for m, tnum in members:
        if not _team_matches_academic_year(tnum, yr_filter):
            continue
        addr = _resolve_member_email(m)
        if addr and VALID_EMAIL_RE.match(addr):
            ident = ("S", int(m.student_id)) if m.student_id is not None else ("M", int(m.id))
            email_to_idents.setdefault(addr, []).append(ident)

    for sid, tmid, remail, tnum in sent_student_q.all():
        if tnum and not _team_matches_academic_year(tnum, yr_filter):
            continue
        if sid is not None:
            ident = ("S", int(sid))
            if ident in eligible_student_keys:
                notified_student_keys.add(ident)
        elif tmid is not None:
            ident = ("M", int(tmid))
            if ident in eligible_student_keys:
                notified_student_keys.add(ident)
        elif remail:
            for ident in email_to_idents.get(remail.strip().lower(), []):
                if ident in eligible_student_keys:
                    notified_student_keys.add(ident)

    eligible_students = len(eligible_student_keys)
    student_notified = min(eligible_students, len(notified_student_keys))
    student_remaining = max(0, eligible_students - student_notified)
    student_cov_pct = round((student_notified / eligible_students) * 100.0, 1) if eligible_students > 0 else 0.0

    # 3. Team notification coverage (strictly summing to total_eligible_teams)
    fully_notified_teams = 0
    partially_notified_teams = 0
    not_notified_teams = 0
    for tid in team_numbers_in_scope:
        m_idents = team_member_keys.get(tid, [])
        if not m_idents:
            not_notified_teams += 1
            continue
        notified_in_team = sum(1 for ident in set(m_idents) if ident in notified_student_keys)
        unique_in_team = len(set(m_idents))
        if notified_in_team >= unique_in_team:
            fully_notified_teams += 1
        elif notified_in_team > 0:
            partially_notified_teams += 1
        else:
            not_notified_teams += 1
    total_eligible_teams = len(team_numbers_in_scope)

    # 4. Separate Faculty coverage
    active_faculties = db.query(Faculty).filter(Faculty.status == "Active").all()
    eligible_fac_ids = {
        f.id for f in active_faculties if f.email and VALID_EMAIL_RE.match(f.email.strip().lower())
    }
    fac_event_filter = (
        (coverage_event,)
        if coverage_event in ("FACULTY_REQUEST_RECEIVED", "FINAL_FACULTY_ALLOCATION", "REQUEST_WITHDRAWN")
        else ("FACULTY_REQUEST_RECEIVED", "FINAL_FACULTY_ALLOCATION")
    )
    notified_fac_ids = {
        int(r[0])
        for r in db.query(EmailLog.faculty_id)
        .filter(
            EmailLog.recipient_role == "FACULTY",
            EmailLog.faculty_id.isnot(None),
            EmailLog.notification_type.in_(fac_event_filter),
            EmailLog.status.in_(("SENT", "ACCEPTED", "DELIVERED")),
        )
        .distinct()
        .all()
        if r[0] is not None and int(r[0]) in eligible_fac_ids
    }
    eligible_faculty_count = len(eligible_fac_ids)
    faculty_notified_count = len(notified_fac_ids)
    faculty_remaining_count = max(0, eligible_faculty_count - faculty_notified_count)
    faculty_cov_pct = round((faculty_notified_count / eligible_faculty_count) * 100.0, 1) if eligible_faculty_count > 0 else 0.0

    # 5. Mutually exclusive EmailLog job state counts (filtered by event/year if selected)
    state_q = db.query(EmailLog)
    if notification_type and notification_type.strip():
        state_q = state_q.filter(EmailLog.notification_type == coverage_event)
    if yr_filter:
        state_q = state_q.filter(EmailLog.academic_year.ilike(f"%{yr_filter}%"))

    rows_state = state_q.with_entities(
        EmailLog.status,
        EmailLog.next_retry_at,
        EmailLog.attempts,
        EmailLog.sent_at,
        EmailLog.last_webhook_event_type,
    ).all()

    total_jobs = len(rows_state)
    gmail_accepted = 0
    legacy_accepted = 0
    queued = 0
    processing = 0
    retry_scheduled = 0
    failed = 0
    cancelled = 0
    unknown_outcome = 0
    bounced = 0
    complained = 0
    retry_attempts = 0
    last_successful_at = None

    for st, next_retry, att, s_at, wb_type in rows_state:
        st_u = (st or "").upper()
        if (att or 0) > 1:
            retry_attempts += int(att) - 1
        if wb_type == "email.bounced":
            bounced += 1
        elif wb_type == "email.complained":
            complained += 1

        if st_u in ("SENT", "ACCEPTED", "DELIVERED"):
            gmail_accepted += 1
            if st_u == "ACCEPTED":
                legacy_accepted += 1
            if s_at and (last_successful_at is None or s_at > last_successful_at):
                last_successful_at = s_at
        elif st_u in ("PENDING", "QUEUED"):
            if next_retry is not None:
                retry_scheduled += 1
            else:
                queued += 1
        elif st_u in ("SENDING", "PROCESSING"):
            processing += 1
        elif st_u == "RETRY_SCHEDULED":
            retry_scheduled += 1
        elif st_u == "FAILED":
            failed += 1
        elif st_u == "CANCELLED":
            cancelled += 1
        elif st_u == "UNKNOWN_OUTCOME":
            unknown_outcome += 1

    return {
        "coverage_event": coverage_event,
        "coverage_academic_year": yr_filter,
        "total_emails": total_jobs,
        "eligible_students_count": eligible_students,
        "total_registered_students": total_registered_students,
        "valid_email_addresses": eligible_students,
        "missing_email_addresses": missing_addresses,
        "duplicate_addresses": duplicate_addresses,
        "student_notified_count": student_notified,
        "remaining_count": student_remaining,
        "student_coverage_pct": student_cov_pct,
        "total_teams": total_eligible_teams,
        "teams_notified_count": fully_notified_teams + partially_notified_teams,
        "fully_notified_teams": fully_notified_teams,
        "partially_notified_teams": partially_notified_teams,
        "not_notified_teams": not_notified_teams,
        "eligible_faculty_count": eligible_faculty_count,
        "faculty_notified_count": faculty_notified_count,
        "faculty_remaining_count": faculty_remaining_count,
        "faculty_coverage_pct": faculty_cov_pct,
        "gmail_accepted_count": gmail_accepted,
        "sent_count": student_notified,
        "accepted_count": gmail_accepted,
        "delivered_count": 0,
        "queued_count": queued,
        "processing_count": processing,
        "sending_count": processing,
        "retry_scheduled_count": retry_scheduled,
        "pending_count": queued + processing + retry_scheduled,
        "failed_count": failed,
        "cancelled_count": cancelled,
        "unknown_outcome_count": unknown_outcome,
        "bounced_count": bounced,
        "complained_count": complained,
        "retry_count": retry_attempts,
        "legacy_accepted_status_count": legacy_accepted,
        "last_successful_at": last_successful_at,
    }


def reconcile_email_statistics(db: Session) -> dict:
    """Reconcile PostgreSQL email job states, recover stale SENDING leases, and report discrepancies without sending."""
    stale_recovered = recover_stale_email_jobs()
    stats = compute_email_coverage_stats(db)
    missing_fa = preview_missing_final_acceptance_emails(db)

    from sqlalchemy import func
    dup_logical = int(
        db.query(func.count())
        .select_from(
            db.query(EmailLog.idempotency_key)
            .filter(EmailLog.idempotency_key.isnot(None))
            .group_by(EmailLog.idempotency_key)
            .having(func.count(EmailLog.id) > 1)
            .subquery()
        )
        .scalar()
        or 0
    )

    return {
        "ok": True,
        "stale_sending_recovered": stale_recovered,
        "total_email_jobs": stats["total_emails"],
        "gmail_accepted_jobs": stats["gmail_accepted_count"],
        "queued_jobs": stats["queued_count"],
        "processing_jobs": stats["processing_count"],
        "retry_scheduled_jobs": stats["retry_scheduled_count"],
        "failed_jobs": stats["failed_count"],
        "duplicate_logical_jobs": dup_logical,
        "legacy_accepted_status_count": stats["legacy_accepted_status_count"],
        "missing_final_acceptance_students": missing_fa["missing_student_emails_count"],
        "missing_final_acceptance_faculty": missing_fa["missing_faculty_emails_count"],
        "eligible_students_total": stats["eligible_students_count"],
        "team_reg_notified_students": stats["student_notified_count"],
        "team_reg_remaining_students": stats["remaining_count"],
        "message": (
            f"Reconciled {stats['total_emails']} email jobs: recovered {stale_recovered} stale SENDING lease(s), "
            f"{stats['gmail_accepted_count']} Gmail Accepted, {stats['queued_count']} Queued, "
            f"{stats['processing_count']} Processing, {stats['failed_count']} Failed. "
            f"Student coverage (Team Registration): {stats['student_notified_count']}/{stats['eligible_students_count']} "
            f"({stats['student_coverage_pct']}%)."
        ),
    }


def enqueue_final_acceptance_notifications(
    db: Session,
    *,
    faculty,
    approved_teams: list[Team],
    rejected_teams: list[Team],
    finalization_scope: str,
    final_accepted_at: datetime | None = None,
    year_resolver=None,
) -> list[EmailLog]:
    """Persist Event 5 (Student Final Acceptance + Consolidated Faculty Allocation) & Event 6 (Final Rejection)."""
    from app.services.email_templates import (
        build_faculty_final_allocation_email,
        build_final_rejection_email,
        build_student_final_acceptance_email,
    )

    queued: list[EmailLog] = []
    scope_slug = re.sub(r"[^a-z0-9]+", "_", finalization_scope.lower()).strip("_") or "all"
    event_id = f"final_accept:fac:{faculty.id}:scope:{scope_slug}"

    faculty_team_rows: list[dict] = []
    for team in approved_teams:
        alloc_ver = int(getattr(team, "allocation_version", 1) or 1)
        members_sorted = sorted(team.members, key=lambda m: m.member_order)
        leader = next((m for m in members_sorted if m.is_leader), members_sorted[0] if members_sorted else None)
        leader_name = leader.student_name if leader else "Team Leader"
        yr_label = year_resolver(team) if year_resolver else "All Years"
        faculty_team_rows.append(
            {
                "team_number": team.team_number,
                "academic_year": yr_label,
                "leader_name": leader_name,
                "team_size": team.team_size,
            }
        )
        members_rows = _team_members_template_rows(team)
        for member in members_sorted:
            addr = _resolve_member_email(member)
            if not VALID_EMAIL_RE.match(addr):
                continue
            subj, txt, htm = build_student_final_acceptance_email(
                student_name=member.student_name,
                team_number=team.team_number,
                academic_year=yr_label,
                leader_name=leader_name,
                team_size=team.team_size,
                faculty_name=faculty.name,
                faculty_designation=getattr(faculty, "designation", None) or "Faculty",
                final_accepted_at=final_accepted_at,
                members=members_rows,
            )
            job = _enqueue_outbox_job(
                db,
                idempotency_key=f"FINAL_STUDENT_ACCEPTANCE:team:{team.id}:ver:{alloc_ver}:member:{member.id}",
                notification_type="FINAL_STUDENT_ACCEPTANCE",
                recipient_role="STUDENT",
                recipient_name=member.student_name,
                recipient_email=addr,
                subject=subj,
                text_body=txt,
                html_body=htm,
                team_id=team.id,
                team_member_id=member.id,
                student_id=member.student_id,
                faculty_id=faculty.id,
                academic_year=yr_label,
                team_size=team.team_size,
                event_id=event_id,
                approval_decision="APPROVED",
            )
            if job is not None:
                queued.append(job)

    fac_email = _resolve_faculty_email(db, faculty)
    if fac_email and faculty_team_rows:
        subj, txt, htm = build_faculty_final_allocation_email(
            faculty_name=faculty.name,
            finalization_scope=finalization_scope,
            teams=faculty_team_rows,
        )
        job = _enqueue_outbox_job(
            db,
            idempotency_key=f"FINAL_FACULTY_ALLOCATION:fac:{faculty.id}:scope:{scope_slug}",
            notification_type="FINAL_FACULTY_ALLOCATION",
            recipient_role="FACULTY",
            recipient_name=faculty.name,
            recipient_email=fac_email,
            subject=subj,
            text_body=txt,
            html_body=htm,
            team_id=approved_teams[0].id if len(approved_teams) == 1 else None,
            faculty_id=faculty.id,
            academic_year=finalization_scope,
            event_id=event_id,
            approval_decision="APPROVED",
        )
        if job is not None:
            queued.append(job)

    for team in rejected_teams:
        alloc_ver = int(getattr(team, "allocation_version", 1) or 1)
        yr_label = year_resolver(team) if year_resolver else "All Years"
        for member in sorted(team.members, key=lambda m: m.member_order):
            addr = _resolve_member_email(member)
            if not VALID_EMAIL_RE.match(addr):
                continue
            subj, txt, htm = build_final_rejection_email(
                recipient_name=member.student_name,
                team_number=team.team_number,
                academic_year=yr_label,
                team_size=team.team_size,
                faculty_name=faculty.name,
                rejection_reason=getattr(team, "rejection_reason", None),
                is_faculty=False,
            )
            job = _enqueue_outbox_job(
                db,
                idempotency_key=f"FINAL_REJECTION:team:{team.id}:ver:{alloc_ver}:member:{member.id}",
                notification_type="FINAL_REJECTION",
                recipient_role="STUDENT",
                recipient_name=member.student_name,
                recipient_email=addr,
                subject=subj,
                text_body=txt,
                html_body=htm,
                team_id=team.id,
                team_member_id=member.id,
                student_id=member.student_id,
                faculty_id=faculty.id,
                academic_year=yr_label,
                team_size=team.team_size,
                event_id=event_id,
                approval_decision="REJECTED",
            )
            if job is not None:
                queued.append(job)

    return queued


def _collect_final_acceptance_groups(db: Session) -> tuple[list[Team], dict[tuple[int, str], tuple[object, list[Team]]]]:
    """Load all finally-accepted teams and group them by (faculty.id, academic_year)."""
    from app.models import Faculty, FacultyTeamAllocation
    from app.services.faculty_service import resolve_team_academic_year

    teams = (
        db.query(Team)
        .options(
            joinedload(Team.members).joinedload(TeamMember.student),
            joinedload(Team.leader),
        )
        .filter(Team.is_final_accepted.is_(True))
        .order_by(Team.id.asc())
        .all()
    )
    if not teams:
        return [], {}

    team_ids = [t.id for t in teams]
    approved_allocs = (
        db.query(FacultyTeamAllocation)
        .filter(FacultyTeamAllocation.team_id.in_(team_ids))
        .all()
    )
    alloc_fac_by_team = {a.team_id: a.faculty_id for a in approved_allocs}
    fac_ids = {
        fid
        for fid in (
            *(t.final_accepted_by for t in teams),
            *(alloc_fac_by_team.get(t.id) for t in teams),
        )
        if fid is not None
    }
    fac_map = (
        {f.id: f for f in db.query(Faculty).filter(Faculty.id.in_(fac_ids)).all()}
        if fac_ids
        else {}
    )

    groups: dict[tuple[int, str], tuple[object, list[Team]]] = {}
    for team in teams:
        fac_id = team.final_accepted_by or alloc_fac_by_team.get(team.id)
        fac = fac_map.get(fac_id) if fac_id else None
        if fac is None:
            continue
        yr_label, is_known_yr, _ = resolve_team_academic_year(team.team_number)
        if not is_known_yr:
            yr_label = "Second Year" if (team.team_number or "").upper().startswith("25") else "Third Year"
        key = (fac.id, yr_label)
        if key not in groups:
            groups[key] = (fac, [])
        groups[key][1].append(team)
    return teams, groups


def preview_missing_final_acceptance_emails(db: Session) -> dict:
    """Count missing and pending final acceptance notifications for all finally-accepted teams."""
    teams, groups = _collect_final_acceptance_groups(db)
    expected_keys: list[tuple[str, str]] = []
    for (fac_id, yr_label), (fac, grp_teams) in groups.items():
        scope_slug = re.sub(r"[^a-z0-9]+", "_", yr_label.lower()).strip("_") or "all"
        fac_email = _resolve_faculty_email(db, fac)
        if fac_email:
            expected_keys.append((f"FINAL_FACULTY_ALLOCATION:fac:{fac_id}:scope:{scope_slug}", "FACULTY"))
        for team in grp_teams:
            alloc_ver = int(getattr(team, "allocation_version", 1) or 1)
            for member in sorted(team.members, key=lambda m: m.member_order):
                addr = _resolve_member_email(member)
                if VALID_EMAIL_RE.match(addr):
                    expected_keys.append(
                        (f"FINAL_STUDENT_ACCEPTANCE:team:{team.id}:ver:{alloc_ver}:member:{member.id}", "STUDENT")
                    )

    key_list = [k for k, _ in expected_keys]
    existing_by_key: dict[str, str] = {}
    if key_list:
        for row in (
            db.query(EmailLog.idempotency_key, EmailLog.status)
            .filter(EmailLog.idempotency_key.in_(key_list))
            .all()
        ):
            if row[0]:
                existing_by_key[row[0]] = (row[1] or "").upper()

    missing_student = 0
    missing_faculty = 0
    pending_existing = 0
    already_sent = 0
    for key, role in expected_keys:
        st = existing_by_key.get(key)
        if st is None:
            if role == "FACULTY":
                missing_faculty += 1
            else:
                missing_student += 1
        elif st in ("SENT", "ACCEPTED", "DELIVERED"):
            already_sent += 1
        else:
            pending_existing += 1

    return {
        "final_accepted_teams_count": len(teams),
        "missing_student_emails_count": missing_student,
        "missing_faculty_emails_count": missing_faculty,
        "pending_existing_count": pending_existing,
        "already_sent_count": already_sent,
        "total_to_process": missing_student + missing_faculty + pending_existing,
    }


def recover_missing_final_acceptance_emails(db: Session) -> dict:
    """Create missing final acceptance EmailLog jobs (idempotent) and trigger background Gmail dispatch."""
    teams, groups = _collect_final_acceptance_groups(db)
    preview = preview_missing_final_acceptance_emails(db)
    newly_created_student = 0
    newly_created_faculty = 0

    for (_fac_id, yr_label), (fac, grp_teams) in groups.items():
        latest_ts = max(
            (t.final_accepted_at for t in grp_teams if t.final_accepted_at is not None),
            default=fac.final_accepted_at,
        )
        jobs = enqueue_final_acceptance_notifications(
            db,
            faculty=fac,
            approved_teams=grp_teams,
            rejected_teams=[],
            finalization_scope=yr_label,
            final_accepted_at=latest_ts,
            year_resolver=lambda _t, _yr=yr_label: _yr,
        )
        for job in jobs:
            if job.id is None:
                if job.recipient_role == "FACULTY":
                    newly_created_faculty += 1
                else:
                    newly_created_student += 1

    db.commit()
    triggered = _trigger_background_email_queue(notification_types=AUTO_EVENT_NOTIFICATION_TYPES)
    return {
        "ok": True,
        "final_accepted_teams_count": len(teams),
        "queued_student_emails": newly_created_student,
        "queued_faculty_emails": newly_created_faculty,
        "pending_existing_count": preview["pending_existing_count"],
        "already_sent_count": preview["already_sent_count"],
        "queue_triggered": triggered,
        "message": (
            f"Queued {newly_created_student} missing student and {newly_created_faculty} missing faculty "
            f"final acceptance email(s); dispatching {newly_created_student + newly_created_faculty + preview['pending_existing_count']} pending job(s) in background."
        ),
    }


def _team_matches_academic_year(team_number: str | None, academic_year: str | None) -> bool:
    if not academic_year or not academic_year.strip():
        return True
    yr = academic_year.strip().lower()
    tn = (team_number or "").strip().upper()
    if "second" in yr or "25cse" in yr or yr == "ii year":
        return tn.startswith("25CSE")
    if "third" in yr or "24cse" in yr or yr == "iii year":
        return tn.startswith("24CSE")
    return True


def compute_email_coverage_stats(
    db: Session,
    *,
    notification_type: str | None = None,
    academic_year: str | None = None,
) -> dict:
    """Compute event-scoped, year-scoped student/faculty/team coverage and mutually exclusive job counts."""
    from sqlalchemy import func
    from app.models import Faculty

    coverage_event = (notification_type or "").strip().upper() or "TEAM_REGISTRATION"
    yr_filter = (academic_year or "").strip() or None

    # 1. Eligible teams & members in academic year scope (primary identity: student_id or member.id)
    members = (
        db.query(TeamMember, Team.team_number)
        .join(Team, Team.id == TeamMember.team_id)
        .options(joinedload(TeamMember.student))
        .filter(Team.team_size.in_((2, 3, 4)))
        .all()
    )

    eligible_student_keys: set[tuple[str, int]] = set()
    team_member_keys: dict[int, list[tuple[str, int]]] = {}
    team_numbers_in_scope: set[int] = set()
    valid_addr_set: set[str] = set()
    duplicate_addresses = 0
    missing_addresses = 0
    total_registered_students = 0

    for m, tnum in members:
        if not _team_matches_academic_year(tnum, yr_filter):
            continue
        total_registered_students += 1
        team_numbers_in_scope.add(m.team_id)
        addr = _resolve_member_email(m)
        if not addr or not VALID_EMAIL_RE.match(addr):
            missing_addresses += 1
            continue
        if addr in valid_addr_set:
            duplicate_addresses += 1
        else:
            valid_addr_set.add(addr)
        ident = ("S", int(m.student_id)) if m.student_id is not None else ("M", int(m.id))
        eligible_student_keys.add(ident)
        team_member_keys.setdefault(m.team_id, []).append(ident)

    # 2. Successful student notifications for the selected coverage_event ONLY
    sent_student_q = db.query(
        EmailLog.student_id,
        EmailLog.team_member_id,
        EmailLog.recipient_email,
        Team.team_number,
    ).outerjoin(Team, Team.id == EmailLog.team_id).filter(
        EmailLog.notification_type == coverage_event,
        EmailLog.recipient_role == "STUDENT",
        EmailLog.status.in_(("SENT", "ACCEPTED", "DELIVERED")),
    )
    notified_student_keys: set[tuple[str, int]] = set()
    # Map email -> member keys only for legacy logs missing student_id/team_member_id
    email_to_idents: dict[str, list[tuple[str, int]]] = {}
    for m, tnum in members:
        if not _team_matches_academic_year(tnum, yr_filter):
            continue
        addr = _resolve_member_email(m)
        if addr and VALID_EMAIL_RE.match(addr):
            ident = ("S", int(m.student_id)) if m.student_id is not None else ("M", int(m.id))
            email_to_idents.setdefault(addr, []).append(ident)

    for sid, tmid, remail, tnum in sent_student_q.all():
        if tnum and not _team_matches_academic_year(tnum, yr_filter):
            continue
        if sid is not None:
            ident = ("S", int(sid))
            if ident in eligible_student_keys:
                notified_student_keys.add(ident)
        elif tmid is not None:
            ident = ("M", int(tmid))
            if ident in eligible_student_keys:
                notified_student_keys.add(ident)
        elif remail:
            for ident in email_to_idents.get(remail.strip().lower(), []):
                if ident in eligible_student_keys:
                    notified_student_keys.add(ident)

    eligible_students = len(eligible_student_keys)
    student_notified = min(eligible_students, len(notified_student_keys))
    student_remaining = max(0, eligible_students - student_notified)
    student_cov_pct = round((student_notified / eligible_students) * 100.0, 1) if eligible_students > 0 else 0.0

    # 3. Team notification coverage (strictly summing to total_eligible_teams)
    fully_notified_teams = 0
    partially_notified_teams = 0
    not_notified_teams = 0
    for tid in team_numbers_in_scope:
        m_idents = team_member_keys.get(tid, [])
        if not m_idents:
            not_notified_teams += 1
            continue
        notified_in_team = sum(1 for ident in set(m_idents) if ident in notified_student_keys)
        unique_in_team = len(set(m_idents))
        if notified_in_team >= unique_in_team:
            fully_notified_teams += 1
        elif notified_in_team > 0:
            partially_notified_teams += 1
        else:
            not_notified_teams += 1
    total_eligible_teams = len(team_numbers_in_scope)

    # 4. Separate Faculty coverage
    active_faculties = db.query(Faculty).filter(Faculty.status == "Active").all()
    eligible_fac_ids = {
        f.id for f in active_faculties if f.email and VALID_EMAIL_RE.match(f.email.strip().lower())
    }
    fac_event_filter = (
        (coverage_event,)
        if coverage_event in ("FACULTY_REQUEST_RECEIVED", "FINAL_FACULTY_ALLOCATION", "REQUEST_WITHDRAWN")
        else ("FACULTY_REQUEST_RECEIVED", "FINAL_FACULTY_ALLOCATION")
    )
    notified_fac_ids = {
        int(r[0])
        for r in db.query(EmailLog.faculty_id)
        .filter(
            EmailLog.recipient_role == "FACULTY",
            EmailLog.faculty_id.isnot(None),
            EmailLog.notification_type.in_(fac_event_filter),
            EmailLog.status.in_(("SENT", "ACCEPTED", "DELIVERED")),
        )
        .distinct()
        .all()
        if r[0] is not None and int(r[0]) in eligible_fac_ids
    }
    eligible_faculty_count = len(eligible_fac_ids)
    faculty_notified_count = len(notified_fac_ids)
    faculty_remaining_count = max(0, eligible_faculty_count - faculty_notified_count)
    faculty_cov_pct = round((faculty_notified_count / eligible_faculty_count) * 100.0, 1) if eligible_faculty_count > 0 else 0.0

    # 5. Mutually exclusive EmailLog job state counts (filtered by event/year if selected)
    state_q = db.query(EmailLog)
    if notification_type and notification_type.strip():
        state_q = state_q.filter(EmailLog.notification_type == coverage_event)
    if yr_filter:
        state_q = state_q.filter(EmailLog.academic_year.ilike(f"%{yr_filter}%"))

    rows_state = state_q.with_entities(
        EmailLog.status,
        EmailLog.next_retry_at,
        EmailLog.attempts,
        EmailLog.sent_at,
        EmailLog.last_webhook_event_type,
    ).all()

    total_jobs = len(rows_state)
    gmail_accepted = 0
    legacy_accepted = 0
    queued = 0
    processing = 0
    retry_scheduled = 0
    failed = 0
    cancelled = 0
    unknown_outcome = 0
    bounced = 0
    complained = 0
    retry_attempts = 0
    last_successful_at = None

    for st, next_retry, att, s_at, wb_type in rows_state:
        st_u = (st or "").upper()
        if (att or 0) > 1:
            retry_attempts += int(att) - 1
        if wb_type == "email.bounced":
            bounced += 1
        elif wb_type == "email.complained":
            complained += 1

        if st_u in ("SENT", "ACCEPTED", "DELIVERED"):
            gmail_accepted += 1
            if st_u == "ACCEPTED":
                legacy_accepted += 1
            if s_at and (last_successful_at is None or s_at > last_successful_at):
                last_successful_at = s_at
        elif st_u in ("PENDING", "QUEUED"):
            if next_retry is not None:
                retry_scheduled += 1
            else:
                queued += 1
        elif st_u in ("SENDING", "PROCESSING"):
            processing += 1
        elif st_u == "RETRY_SCHEDULED":
            retry_scheduled += 1
        elif st_u == "FAILED":
            failed += 1
        elif st_u == "CANCELLED":
            cancelled += 1
        elif st_u == "UNKNOWN_OUTCOME":
            unknown_outcome += 1

    return {
        "coverage_event": coverage_event,
        "coverage_academic_year": yr_filter,
        "total_emails": total_jobs,
        "eligible_students_count": eligible_students,
        "total_registered_students": total_registered_students,
        "valid_email_addresses": eligible_students,
        "missing_email_addresses": missing_addresses,
        "duplicate_addresses": duplicate_addresses,
        "student_notified_count": student_notified,
        "remaining_count": student_remaining,
        "student_coverage_pct": student_cov_pct,
        "total_teams": total_eligible_teams,
        "teams_notified_count": fully_notified_teams + partially_notified_teams,
        "fully_notified_teams": fully_notified_teams,
        "partially_notified_teams": partially_notified_teams,
        "not_notified_teams": not_notified_teams,
        "eligible_faculty_count": eligible_faculty_count,
        "faculty_notified_count": faculty_notified_count,
        "faculty_remaining_count": faculty_remaining_count,
        "faculty_coverage_pct": faculty_cov_pct,
        "gmail_accepted_count": gmail_accepted,
        "sent_count": student_notified,
        "accepted_count": gmail_accepted,
        "delivered_count": 0,
        "queued_count": queued,
        "processing_count": processing,
        "sending_count": processing,
        "retry_scheduled_count": retry_scheduled,
        "pending_count": queued + processing + retry_scheduled,
        "failed_count": failed,
        "cancelled_count": cancelled,
        "unknown_outcome_count": unknown_outcome,
        "bounced_count": bounced,
        "complained_count": complained,
        "retry_count": retry_attempts,
        "legacy_accepted_status_count": legacy_accepted,
        "last_successful_at": last_successful_at,
    }


def reconcile_email_statistics(db: Session) -> dict:
    """Reconcile PostgreSQL email job states, recover stale SENDING leases, and report discrepancies without sending."""
    stale_recovered = recover_stale_email_jobs()
    stats = compute_email_coverage_stats(db)
    missing_fa = preview_missing_final_acceptance_emails(db)

    from sqlalchemy import func
    dup_logical = int(
        db.query(func.count())
        .select_from(
            db.query(EmailLog.idempotency_key)
            .filter(EmailLog.idempotency_key.isnot(None))
            .group_by(EmailLog.idempotency_key)
            .having(func.count(EmailLog.id) > 1)
            .subquery()
        )
        .scalar()
        or 0
    )

    return {
        "ok": True,
        "stale_sending_recovered": stale_recovered,
        "total_email_jobs": stats["total_emails"],
        "gmail_accepted_jobs": stats["gmail_accepted_count"],
        "queued_jobs": stats["queued_count"],
        "processing_jobs": stats["processing_count"],
        "retry_scheduled_jobs": stats["retry_scheduled_count"],
        "failed_jobs": stats["failed_count"],
        "duplicate_logical_jobs": dup_logical,
        "legacy_accepted_status_count": stats["legacy_accepted_status_count"],
        "missing_final_acceptance_students": missing_fa["missing_student_emails_count"],
        "missing_final_acceptance_faculty": missing_fa["missing_faculty_emails_count"],
        "eligible_students_total": stats["eligible_students_count"],
        "team_reg_notified_students": stats["student_notified_count"],
        "team_reg_remaining_students": stats["remaining_count"],
        "message": (
            f"Reconciled {stats['total_emails']} email jobs: recovered {stale_recovered} stale SENDING lease(s), "
            f"{stats['gmail_accepted_count']} Gmail Accepted, {stats['queued_count']} Queued, "
            f"{stats['processing_count']} Processing, {stats['failed_count']} Failed. "
            f"Student coverage (Team Registration): {stats['student_notified_count']}/{stats['eligible_students_count']} "
            f"({stats['student_coverage_pct']}%)."
        ),
    }
