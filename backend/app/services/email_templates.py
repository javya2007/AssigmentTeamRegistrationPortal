"""Responsive, email-client-safe HTML and plain-text templates for all portal notification events."""

from __future__ import annotations

from datetime import datetime, timezone
import html
import os

BRAND_NAVY = "#010D47"
BRAND_CYAN = "#0891B2"
BRAND_BG = "#F4F5FA"
BRAND_TEXT = "#1E293B"
BRAND_BORDER = "#E2E8F0"

STATUS_STYLES: dict[str, dict[str, str]] = {
    "PENDING APPROVAL": {
        "text": "#92400E",
        "bg": "#FEF3C7",
        "accent": "#D97706",
        "icon": "&#9203;",
    },
    "FACULTY APPROVED": {
        "text": "#1E40AF",
        "bg": "#DBEAFE",
        "accent": "#2563EB",
        "icon": "&#10003;",
    },
    "AWAITING FINAL ACCEPTANCE": {
        "text": "#6B21A8",
        "bg": "#F3E8FF",
        "accent": "#9333EA",
        "icon": "&#9203;",
    },
    "FINALLY ACCEPTED": {
        "text": "#166534",
        "bg": "#DCFCE7",
        "accent": "#16A34A",
        "icon": "&#10004;",
    },
    "REJECTED": {
        "text": "#991B1B",
        "bg": "#FEE2E2",
        "accent": "#DC2626",
        "icon": "&#10006;",
    },
    "WITHDRAWN": {
        "text": "#374151",
        "bg": "#E5E7EB",
        "accent": "#6B7280",
        "icon": "&#8617;",
    },
    "EMAIL QUEUED": {
        "text": "#155E75",
        "bg": "#CFFAFE",
        "accent": "#0891B2",
        "icon": "&#9993;",
    },
    "EMAIL SENT": {
        "text": "#166534",
        "bg": "#DCFCE7",
        "accent": "#16A34A",
        "icon": "&#10004;",
    },
    "EMAIL FAILED": {
        "text": "#991B1B",
        "bg": "#FEE2E2",
        "accent": "#DC2626",
        "icon": "&#9888;",
    },
    "RETRY SCHEDULED": {
        "text": "#9A3412",
        "bg": "#FFEDD5",
        "accent": "#EA580C",
        "icon": "&#8635;",
    },
    "PROCESSING": {
        "text": "#1E40AF",
        "bg": "#DBEAFE",
        "accent": "#2563EB",
        "icon": "&#9881;",
    },
    "NOT ALLOCATED": {
        "text": "#475569",
        "bg": "#F1F5F9",
        "accent": "#64748B",
        "icon": "&#8212;",
    },
}


def get_portal_base_url() -> str:
    raw = (
        os.getenv("FRONTEND_URL")
        or os.getenv("CLIENT_URL")
        or "https://assignment-link-faculty-portal.up.railway.app"
    ).strip()
    return raw.rstrip("/")


def format_dt_ist(dt: datetime | None = None) -> str:
    target = dt or datetime.now(timezone.utc)
    if target.tzinfo is None:
        target = target.replace(tzinfo=timezone.utc)
    return target.strftime("%d %b %Y, %I:%M %p UTC")


def _status_badge_html(label: str) -> str:
    key = label.strip().upper()
    style = STATUS_STYLES.get(key, STATUS_STYLES["PENDING APPROVAL"])
    return (
        f'<span style="display:inline-block;padding:5px 12px;border-radius:999px;'
        f'background-color:{style["bg"]};color:{style["text"]};'
        f'border:1px solid {style["accent"]};font-size:12px;font-weight:700;'
        f'letter-spacing:0.4px;text-transform:uppercase;">'
        f'{style["icon"]} {html.escape(label)}</span>'
    )


def _kv_table_html(rows: list[tuple[str, str]]) -> str:
    cells = []
    for k, v in rows:
        cells.append(
            f'<tr>'
            f'<td style="padding:8px 12px;border-bottom:1px solid {BRAND_BORDER};'
            f'color:#475569;font-size:13px;font-weight:600;width:40%;">{html.escape(k)}</td>'
            f'<td style="padding:8px 12px;border-bottom:1px solid {BRAND_BORDER};'
            f'color:{BRAND_TEXT};font-size:13px;font-weight:700;">{v}</td>'
            f'</tr>'
        )
    return (
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'style="border-collapse:collapse;border:1px solid {BRAND_BORDER};border-radius:8px;overflow:hidden;margin:14px 0;">'
        f'{"".join(cells)}</table>'
    )


def _members_table_html(members: list[dict]) -> str:
    header = (
        f'<tr style="background-color:{BRAND_NAVY};color:#FFFFFF;">'
        f'<th align="left" style="padding:9px 10px;font-size:12px;font-weight:700;">S.No</th>'
        f'<th align="left" style="padding:9px 10px;font-size:12px;font-weight:700;">Registration Number</th>'
        f'<th align="left" style="padding:9px 10px;font-size:12px;font-weight:700;">Student Name</th>'
        f'<th align="left" style="padding:9px 10px;font-size:12px;font-weight:700;">Section</th>'
        f'</tr>'
    )
    rows_html = []
    for idx, m in enumerate(members, start=1):
        bg = "#FFFFFF" if idx % 2 == 1 else "#F8FAFC"
        rows_html.append(
            f'<tr style="background-color:{bg};">'
            f'<td style="padding:8px 10px;border-bottom:1px solid {BRAND_BORDER};font-size:13px;color:{BRAND_TEXT};">{idx}</td>'
            f'<td style="padding:8px 10px;border-bottom:1px solid {BRAND_BORDER};font-size:13px;font-family:monospace;color:{BRAND_NAVY};font-weight:700;">{html.escape(str(m.get("registration_number", "")))}</td>'
            f'<td style="padding:8px 10px;border-bottom:1px solid {BRAND_BORDER};font-size:13px;color:{BRAND_TEXT};font-weight:600;">{html.escape(str(m.get("student_name", "")))}</td>'
            f'<td style="padding:8px 10px;border-bottom:1px solid {BRAND_BORDER};font-size:13px;color:#475569;">{html.escape(str(m.get("section", "")))}</td>'
            f'</tr>'
        )
    return (
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'style="border-collapse:collapse;border:1px solid {BRAND_BORDER};margin:14px 0;">'
        f'{header}{"".join(rows_html)}</table>'
    )


def _wrap_email_html(
    *,
    header_title: str,
    status_label: str,
    body_html: str,
    cta_label: str,
    cta_url: str,
    footer_note: str,
) -> str:
    base_url = get_portal_base_url()
    college_logo = f"{base_url}/images/college-logo.jpg"
    dept_logo = f"{base_url}/images/dept-logo.png"
    badge = _status_badge_html(status_label)

    return (
        f'<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8" />'
        f'<meta name="viewport" content="width=device-width,initial-scale=1.0" /></head>'
        f'<body style="margin:0;padding:0;background-color:{BRAND_BG};font-family:Arial,Helvetica,sans-serif;color:{BRAND_TEXT};">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background-color:{BRAND_BG};padding:20px 10px;">'
        f'<tr><td align="center">'
        f'<table role="presentation" width="640" cellpadding="0" cellspacing="0" style="max-width:640px;width:100%;background-color:#FFFFFF;border:1px solid {BRAND_BORDER};border-radius:12px;overflow:hidden;">'
        # Header
        f'<tr><td style="background-color:{BRAND_NAVY};padding:18px 24px;">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
        f'<td align="left" valign="middle">'
        f'<img src="{html.escape(college_logo)}" alt="RGMCET Official Logo" width="44" height="44" style="display:inline-block;vertical-align:middle;border-radius:6px;background:#FFFFFF;padding:2px;" />'
        f'<img src="{html.escape(dept_logo)}" alt="RGMCET CSE Department Logo" width="44" height="44" style="display:inline-block;vertical-align:middle;margin-left:8px;border-radius:6px;background:#FFFFFF;padding:2px;" />'
        f'</td>'
        f'<td align="right" valign="middle" style="color:#FFFFFF;">'
        f'<div style="font-size:11px;color:#67E8F9;font-weight:700;letter-spacing:0.6px;text-transform:uppercase;">RGMCET • Department of CSE</div>'
        f'<div style="font-size:18px;font-weight:800;color:#FFFFFF;margin-top:2px;">{html.escape(header_title)}</div>'
        f'</td></tr></table>'
        f'</td></tr>'
        # Cyan accent bar
        f'<tr><td style="height:4px;background-color:{BRAND_CYAN};font-size:0;line-height:0;">&nbsp;</td></tr>'
        # Status strip + body
        f'<tr><td style="padding:24px;">'
        f'<div style="margin-bottom:16px;">{badge}</div>'
        f'{body_html}'
        f'<table role="presentation" cellpadding="0" cellspacing="0" style="margin:22px 0 8px 0;"><tr>'
        f'<td style="background-color:{BRAND_NAVY};border-radius:8px;">'
        f'<a href="{html.escape(cta_url)}" target="_blank" style="display:inline-block;padding:12px 24px;color:#FFFFFF;font-size:14px;font-weight:700;text-decoration:none;">'
        f'{html.escape(cta_label)} &rarr;</a>'
        f'</td></tr></table>'
        f'</td></tr>'
        # Footer
        f'<tr><td style="background-color:#F8FAFC;border-top:1px solid {BRAND_BORDER};padding:16px 24px;font-size:12px;color:#64748B;line-height:1.5;">'
        f'<strong style="color:{BRAND_NAVY};">Department of Computer Science and Engineering</strong><br/>'
        f'RGMCET, Nandyal<br/>'
        f'<span style="color:#64748B;">{html.escape(footer_note)}</span>'
        f'</td></tr>'
        f'</table>'
        f'</td></tr></table></body></html>'
    )


def build_faculty_request_received_email(
    *,
    faculty_name: str,
    team_number: str,
    academic_year: str,
    leader_name: str,
    team_size: int,
    submitted_at: datetime | None,
    members: list[dict],
) -> tuple[str, str, str]:
    base_url = get_portal_base_url()
    submitted_str = format_dt_ist(submitted_at)
    subject = f"New Faculty Guide Request – {team_number}"
    kv = _kv_table_html([
        ("Team ID", html.escape(team_number)),
        ("Academic Year", html.escape(academic_year)),
        ("Team Leader", html.escape(leader_name)),
        ("Team Size", f"{team_size} Members"),
        ("Request Submitted On", html.escape(submitted_str)),
        ("Current Status", _status_badge_html("PENDING APPROVAL")),
    ])
    body_html = (
        f'<p style="margin:0 0 12px 0;font-size:14px;">Dear <strong>{html.escape(faculty_name)}</strong>,</p>'
        f'<p style="margin:0 0 12px 0;font-size:14px;line-height:1.6;">Greetings from the Department of Computer Science and Engineering, RGMCET.</p>'
        f'<p style="margin:0 0 12px 0;font-size:14px;line-height:1.6;">You have received a new faculty guide selection request from the following student team.</p>'
        f'{kv}'
        f'<h3 style="margin:16px 0 8px 0;font-size:14px;color:{BRAND_NAVY};">Team Members</h3>'
        f'{_members_table_html(members)}'
        f'<p style="margin:14px 0 0 0;font-size:14px;line-height:1.6;">Kindly log in to the Faculty Portal to review the team details and approve or reject the request.</p>'
    )
    html_body = _wrap_email_html(
        header_title="New Faculty Guide Request",
        status_label="PENDING APPROVAL",
        body_html=body_html,
        cta_label="Review Team Request",
        cta_url=f"{base_url}/faculty/login",
        footer_note="This is an automated notification from the Assignment Team Registration Portal.",
    )
    member_lines = "\n".join(
        f"  {idx}. {m.get('registration_number')} - {m.get('student_name')} (Sec {m.get('section')})"
        for idx, m in enumerate(members, start=1)
    )
    text_body = (
        f"Dear {faculty_name},\n\n"
        f"Greetings from the Department of Computer Science and Engineering, RGMCET.\n"
        f"You have received a new faculty guide selection request from the following student team.\n\n"
        f"Team ID: {team_number}\n"
        f"Academic Year: {academic_year}\n"
        f"Team Leader: {leader_name}\n"
        f"Team Size: {team_size} Members\n"
        f"Request Submitted On: {submitted_str}\n"
        f"Current Status: Pending Approval\n\n"
        f"Team Members:\n{member_lines}\n\n"
        f"Kindly log in to the Faculty Portal ({base_url}/faculty/login) to review the team details and approve or reject the request.\n\n"
        f"Department of Computer Science and Engineering\nRGMCET, Nandyal"
    )
    return subject, text_body, html_body


def build_student_request_pending_email(
    *,
    student_name: str,
    team_number: str,
    academic_year: str,
    leader_name: str,
    team_size: int,
    faculty_name: str,
    faculty_designation: str,
    submitted_at: datetime | None,
) -> tuple[str, str, str]:
    base_url = get_portal_base_url()
    submitted_str = format_dt_ist(submitted_at)
    subject = f"Faculty Guide Request Submitted Successfully – {team_number}"
    kv = _kv_table_html([
        ("Team ID", html.escape(team_number)),
        ("Academic Year", html.escape(academic_year)),
        ("Team Leader", html.escape(leader_name)),
        ("Team Size", f"{team_size} Members"),
        ("Selected Faculty Guide", html.escape(faculty_name)),
        ("Faculty Designation", html.escape(faculty_designation or "Faculty")),
        ("Request Submitted On", html.escape(submitted_str)),
        ("Current Status", _status_badge_html("PENDING APPROVAL")),
    ])
    body_html = (
        f'<p style="margin:0 0 12px 0;font-size:14px;">Dear <strong>{html.escape(student_name)}</strong>,</p>'
        f'<p style="margin:0 0 12px 0;font-size:14px;line-height:1.6;">Your team\'s faculty guide selection request has been successfully submitted.</p>'
        f'{kv}'
        f'<p style="margin:12px 0;font-size:14px;line-height:1.6;">Your request is currently awaiting review by the selected faculty guide.</p>'
        f'<p style="margin:0 0 12px 0;font-size:13px;color:#475569;line-height:1.6;">Please note that individual faculty approval does not constitute final confirmation. Your allocation will be officially confirmed after the final acceptance process. You will receive another email once the final acceptance process is completed.</p>'
    )
    html_body = _wrap_email_html(
        header_title="Faculty Guide Request Submitted",
        status_label="PENDING APPROVAL",
        body_html=body_html,
        cta_label="Track Request Status",
        cta_url=f"{base_url}/faculty-guide",
        footer_note="This is an automated notification. No action is required at this stage.",
    )
    text_body = (
        f"Dear {student_name},\n\n"
        f"Your team's faculty guide selection request has been successfully submitted.\n\n"
        f"Team ID: {team_number}\n"
        f"Academic Year: {academic_year}\n"
        f"Team Leader: {leader_name}\n"
        f"Team Size: {team_size} Members\n"
        f"Selected Faculty Guide: {faculty_name} ({faculty_designation or 'Faculty'})\n"
        f"Request Submitted On: {submitted_str}\n"
        f"Current Status: Pending Faculty Approval\n\n"
        f"Please note that individual faculty approval does not constitute final confirmation. "
        f"Your allocation will be officially confirmed after the final acceptance process.\n\n"
        f"Track status: {base_url}/faculty-guide\n\n"
        f"Department of Computer Science and Engineering\nRGMCET, Nandyal"
    )
    return subject, text_body, html_body


def build_student_final_acceptance_email(
    *,
    student_name: str,
    team_number: str,
    academic_year: str,
    leader_name: str,
    team_size: int,
    faculty_name: str,
    faculty_designation: str,
    final_accepted_at: datetime | None,
    members: list[dict],
) -> tuple[str, str, str]:
    base_url = get_portal_base_url()
    accepted_str = format_dt_ist(final_accepted_at)
    subject = f"Final Faculty Guide Allocation Confirmed – {team_number}"
    kv = _kv_table_html([
        ("Team ID", html.escape(team_number)),
        ("Academic Year", html.escape(academic_year)),
        ("Team Leader", html.escape(leader_name)),
        ("Team Size", f"{team_size} Members"),
        ("Assigned Faculty Guide", html.escape(faculty_name)),
        ("Faculty Designation", html.escape(faculty_designation or "Faculty")),
        ("Final Acceptance Date", html.escape(accepted_str)),
        ("Allocation Status", _status_badge_html("FINALLY ACCEPTED")),
    ])
    body_html = (
        f'<p style="margin:0 0 12px 0;font-size:14px;">Dear <strong>{html.escape(student_name)}</strong>,</p>'
        f'<p style="margin:0 0 12px 0;font-size:14px;line-height:1.6;">We are pleased to inform you that your team\'s faculty guide allocation has been officially confirmed following the final acceptance process.</p>'
        f'{kv}'
        f'<h3 style="margin:16px 0 8px 0;font-size:14px;color:{BRAND_NAVY};">Confirmed Team Members</h3>'
        f'{_members_table_html(members)}'
        f'<p style="margin:14px 0 8px 0;font-size:14px;line-height:1.6;">You may now coordinate with your assigned faculty guide regarding project title selection, project development, weekly progress submissions and further academic activities.</p>'
        f'<p style="margin:0;font-size:14px;">We wish your team success in your academic project.</p>'
    )
    html_body = _wrap_email_html(
        header_title="Final Allocation Confirmed",
        status_label="FINALLY ACCEPTED",
        body_html=body_html,
        cta_label="Open Student Portal",
        cta_url=f"{base_url}/status",
        footer_note="This email serves as the official confirmation of your faculty guide allocation.",
    )
    member_lines = "\n".join(
        f"  {idx}. {m.get('registration_number')} - {m.get('student_name')} (Sec {m.get('section')})"
        for idx, m in enumerate(members, start=1)
    )
    text_body = (
        f"Dear {student_name},\n\n"
        f"Your team's faculty guide allocation has been officially confirmed following the final acceptance process.\n\n"
        f"Team ID: {team_number}\n"
        f"Academic Year: {academic_year}\n"
        f"Team Leader: {leader_name}\n"
        f"Team Size: {team_size} Members\n"
        f"Assigned Faculty Guide: {faculty_name} ({faculty_designation or 'Faculty'})\n"
        f"Final Acceptance Date: {accepted_str}\n"
        f"Allocation Status: Finally Accepted\n\n"
        f"Confirmed Team Members:\n{member_lines}\n\n"
        f"Open Student Portal: {base_url}/status\n\n"
        f"Department of Computer Science and Engineering\nRGMCET, Nandyal"
    )
    return subject, text_body, html_body


def build_faculty_final_allocation_email(
    *,
    faculty_name: str,
    finalization_scope: str,
    teams: list[dict],
) -> tuple[str, str, str]:
    base_url = get_portal_base_url()
    subject = f"Final Project Team Allocation Confirmed – {finalization_scope}"
    total_teams = len(teams)
    total_students = sum(int(t.get("team_size") or 0) for t in teams)
    size_counts: dict[int, int] = {}
    for t in teams:
        sz = int(t.get("team_size") or 0)
        size_counts[sz] = size_counts.get(sz, 0) + 1

    summary_rows: list[tuple[str, str]] = [
        ("Finalization Scope", html.escape(finalization_scope)),
        ("Total Assigned Teams", str(total_teams)),
        ("Total Assigned Students", str(total_students)),
    ]
    for sz in sorted(size_counts.keys()):
        summary_rows.append((f"{sz}-Member Teams", str(size_counts[sz])))

    header = (
        f'<tr style="background-color:{BRAND_NAVY};color:#FFFFFF;">'
        f'<th align="left" style="padding:9px 8px;font-size:12px;">S.No</th>'
        f'<th align="left" style="padding:9px 8px;font-size:12px;">Team ID</th>'
        f'<th align="left" style="padding:9px 8px;font-size:12px;">Academic Year</th>'
        f'<th align="left" style="padding:9px 8px;font-size:12px;">Team Leader</th>'
        f'<th align="left" style="padding:9px 8px;font-size:12px;">Team Size</th>'
        f'<th align="left" style="padding:9px 8px;font-size:12px;">Allocation Status</th>'
        f'</tr>'
    )
    rows_html = []
    for idx, t in enumerate(teams, start=1):
        bg = "#FFFFFF" if idx % 2 == 1 else "#F8FAFC"
        rows_html.append(
            f'<tr style="background-color:{bg};">'
            f'<td style="padding:8px;border-bottom:1px solid {BRAND_BORDER};font-size:12px;">{idx}</td>'
            f'<td style="padding:8px;border-bottom:1px solid {BRAND_BORDER};font-size:12px;font-family:monospace;font-weight:700;color:{BRAND_NAVY};">{html.escape(str(t.get("team_number", "")))}</td>'
            f'<td style="padding:8px;border-bottom:1px solid {BRAND_BORDER};font-size:12px;">{html.escape(str(t.get("academic_year", "")))}</td>'
            f'<td style="padding:8px;border-bottom:1px solid {BRAND_BORDER};font-size:12px;font-weight:600;">{html.escape(str(t.get("leader_name", "")))}</td>'
            f'<td style="padding:8px;border-bottom:1px solid {BRAND_BORDER};font-size:12px;">{int(t.get("team_size") or 0)} Members</td>'
            f'<td style="padding:8px;border-bottom:1px solid {BRAND_BORDER};font-size:12px;">{_status_badge_html("FINALLY ACCEPTED")}</td>'
            f'</tr>'
        )
    teams_table = (
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'style="border-collapse:collapse;border:1px solid {BRAND_BORDER};margin:14px 0;">'
        f'{header}{"".join(rows_html)}</table>'
    )
    body_html = (
        f'<p style="margin:0 0 12px 0;font-size:14px;">Dear <strong>{html.escape(faculty_name)}</strong>,</p>'
        f'<p style="margin:0 0 12px 0;font-size:14px;line-height:1.6;">Greetings from the Department of Computer Science and Engineering, RGMCET.</p>'
        f'<p style="margin:0 0 12px 0;font-size:14px;line-height:1.6;">The final faculty guide allocation process has been successfully completed. The following project teams have been officially assigned under your guidance.</p>'
        f'{_kv_table_html(summary_rows)}'
        f'<h3 style="margin:16px 0 8px 0;font-size:14px;color:{BRAND_NAVY};">Confirmed Team Allocations</h3>'
        f'{teams_table}'
        f'<p style="margin:14px 0 8px 0;font-size:14px;line-height:1.6;">You may now access your Faculty Portal to view complete student details, review project titles, monitor weekly progress and manage your assigned teams.</p>'
        f'<p style="margin:0;font-size:14px;">Thank you for your valuable guidance and support.</p>'
    )
    html_body = _wrap_email_html(
        header_title="Final Faculty Allocation Confirmed",
        status_label="FINALLY ACCEPTED",
        body_html=body_html,
        cta_label="Open Faculty Dashboard",
        cta_url=f"{base_url}/faculty/assigned-teams",
        footer_note="This is the official final team allocation notification.",
    )
    team_lines = "\n".join(
        f"  {idx}. {t.get('team_number')} | {t.get('academic_year')} | {t.get('leader_name')} | {t.get('team_size')} Members | FINALLY ACCEPTED"
        for idx, t in enumerate(teams, start=1)
    )
    text_body = (
        f"Dear {faculty_name},\n\n"
        f"The final faculty guide allocation process has been successfully completed ({finalization_scope}).\n"
        f"Total Assigned Teams: {total_teams} | Total Assigned Students: {total_students}\n\n"
        f"Confirmed Team Allocations:\n{team_lines}\n\n"
        f"Open Faculty Dashboard: {base_url}/faculty/assigned-teams\n\n"
        f"Department of Computer Science and Engineering\nRGMCET, Nandyal"
    )
    return subject, text_body, html_body


def build_final_rejection_email(
    *,
    recipient_name: str,
    team_number: str,
    academic_year: str,
    team_size: int,
    faculty_name: str,
    rejection_reason: str | None,
    is_faculty: bool = False,
) -> tuple[str, str, str]:
    base_url = get_portal_base_url()
    subject = f"Final Faculty Guide Allocation Update – {team_number}"
    rows = [
        ("Team ID", html.escape(team_number)),
        ("Academic Year", html.escape(academic_year)),
        ("Team Size", f"{team_size} Members"),
        ("Requested Faculty Guide", html.escape(faculty_name)),
        ("Final Status", _status_badge_html("REJECTED")),
    ]
    cleaned_reason = (rejection_reason or "").strip()
    if cleaned_reason:
        rows.append(("Reason", html.escape(cleaned_reason)))

    next_line = (
        "This team's allocation request has been recorded as Rejected in the finalized batch."
        if is_faculty
        else "Please log in to the Student Portal to review the updated status and available next steps."
    )
    body_html = (
        f'<p style="margin:0 0 12px 0;font-size:14px;">Dear <strong>{html.escape(recipient_name)}</strong>,</p>'
        f'<p style="margin:0 0 12px 0;font-size:14px;line-height:1.6;">The final review of {"this team\'s" if is_faculty else "your team\'s"} faculty guide allocation request has been completed.</p>'
        f'{_kv_table_html(rows)}'
        f'<p style="margin:12px 0 0 0;font-size:14px;line-height:1.6;">{html.escape(next_line)}</p>'
    )
    html_body = _wrap_email_html(
        header_title="Faculty Guide Allocation Status",
        status_label="REJECTED",
        body_html=body_html,
        cta_label="Open Faculty Dashboard" if is_faculty else "View Allocation Status",
        cta_url=f"{base_url}/faculty/assigned-teams" if is_faculty else f"{base_url}/faculty-guide",
        footer_note="This is an automated notification from the Assignment Team Registration Portal.",
    )
    reason_txt = f"Reason: {cleaned_reason}\n" if cleaned_reason else ""
    text_body = (
        f"Dear {recipient_name},\n\n"
        f"The final review of team {team_number}'s faculty guide allocation request has been completed.\n\n"
        f"Team ID: {team_number}\nAcademic Year: {academic_year}\nTeam Size: {team_size} Members\n"
        f"Requested Faculty Guide: {faculty_name}\nFinal Status: Rejected\n{reason_txt}\n"
        f"{next_line}\n\n"
        f"Department of Computer Science and Engineering\nRGMCET, Nandyal"
    )
    return subject, text_body, html_body


def build_faculty_guide_changed_student_email(
    *,
    student_name: str,
    team_number: str,
    previous_faculty_name: str,
    new_faculty_name: str,
    updated_at: datetime | None,
) -> tuple[str, str, str]:
    base_url = get_portal_base_url()
    updated_str = format_dt_ist(updated_at)
    subject = f"Faculty Guide Request Updated – {team_number}"
    kv = _kv_table_html([
        ("Team ID", html.escape(team_number)),
        ("Previous Faculty Guide", html.escape(previous_faculty_name)),
        ("Newly Selected Faculty Guide", html.escape(new_faculty_name)),
        ("Updated Request Status", _status_badge_html("PENDING APPROVAL")),
        ("Updated Date and Time", html.escape(updated_str)),
    ])
    body_html = (
        f'<p style="margin:0 0 12px 0;font-size:14px;">Dear <strong>{html.escape(student_name)}</strong>,</p>'
        f'<p style="margin:0 0 12px 0;font-size:14px;line-height:1.6;">Your team\'s faculty guide selection request has been updated.</p>'
        f'{kv}'
        f'<p style="margin:12px 0 0 0;font-size:14px;line-height:1.6;">The newly selected faculty guide has been notified for review.</p>'
    )
    html_body = _wrap_email_html(
        header_title="Faculty Guide Request Updated",
        status_label="PENDING APPROVAL",
        body_html=body_html,
        cta_label="Track Request Status",
        cta_url=f"{base_url}/faculty-guide",
        footer_note="This is an automated notification from the Assignment Team Registration Portal.",
    )
    text_body = (
        f"Dear {student_name},\n\n"
        f"Your team's faculty guide selection request has been updated.\n\n"
        f"Team ID: {team_number}\nPrevious Faculty Guide: {previous_faculty_name}\n"
        f"Newly Selected Faculty Guide: {new_faculty_name}\nUpdated Status: Pending Approval\n"
        f"Updated On: {updated_str}\n\n"
        f"Track status: {base_url}/faculty-guide\n\n"
        f"Department of Computer Science and Engineering\nRGMCET, Nandyal"
    )
    return subject, text_body, html_body


def build_faculty_request_withdrawn_email(
    *,
    faculty_name: str,
    team_number: str,
    academic_year: str,
    updated_at: datetime | None,
) -> tuple[str, str, str]:
    base_url = get_portal_base_url()
    updated_str = format_dt_ist(updated_at)
    subject = f"Faculty Guide Request Withdrawn – {team_number}"
    kv = _kv_table_html([
        ("Team ID", html.escape(team_number)),
        ("Academic Year", html.escape(academic_year)),
        ("Request Status", _status_badge_html("WITHDRAWN")),
        ("Updated On", html.escape(updated_str)),
    ])
    body_html = (
        f'<p style="margin:0 0 12px 0;font-size:14px;">Dear <strong>{html.escape(faculty_name)}</strong>,</p>'
        f'<p style="margin:0 0 12px 0;font-size:14px;line-height:1.6;">Please note that the previous faculty guide selection request from Team <strong>{html.escape(team_number)}</strong> has been withdrawn because the team selected another faculty guide. The previous request is no longer active.</p>'
        f'{kv}'
    )
    html_body = _wrap_email_html(
        header_title="Faculty Guide Request Withdrawn",
        status_label="WITHDRAWN",
        body_html=body_html,
        cta_label="Open Faculty Dashboard",
        cta_url=f"{base_url}/faculty/assigned-teams",
        footer_note="This is an automated notification from the Assignment Team Registration Portal.",
    )
    text_body = (
        f"Dear {faculty_name},\n\n"
        f"The previous faculty guide selection request from Team {team_number} ({academic_year}) has been withdrawn and is no longer active.\n"
        f"Updated On: {updated_str}\n\n"
        f"Department of Computer Science and Engineering\nRGMCET, Nandyal"
    )
    return subject, text_body, html_body


def render_template_preview(template_key: str) -> dict:
    sample_members = [
        {"registration_number": "24091A0501", "student_name": "A. Student One", "section": "A1"},
        {"registration_number": "24091A0502", "student_name": "B. Student Two", "section": "A1"},
    ]
    sample_teams = [
        {"team_number": "24CSE029", "academic_year": "Third Year", "leader_name": "A. Student One", "team_size": 2},
        {"team_number": "25CSE014", "academic_year": "Second Year", "leader_name": "C. Student Three", "team_size": 3},
    ]
    now = datetime.now(timezone.utc)
    if template_key == "FACULTY_REQUEST_RECEIVED":
        s, t, h = build_faculty_request_received_email(
            faculty_name="Dr. Sample Faculty", team_number="24CSE029", academic_year="Third Year",
            leader_name="A. Student One", team_size=2, submitted_at=now, members=sample_members,
        )
    elif template_key == "STUDENT_REQUEST_PENDING":
        s, t, h = build_student_request_pending_email(
            student_name="A. Student One", team_number="24CSE029", academic_year="Third Year",
            leader_name="A. Student One", team_size=2, faculty_name="Dr. Sample Faculty",
            faculty_designation="Assoc. Professor", submitted_at=now,
        )
    elif template_key == "FINAL_STUDENT_ACCEPTANCE":
        s, t, h = build_student_final_acceptance_email(
            student_name="A. Student One", team_number="24CSE029", academic_year="Third Year",
            leader_name="A. Student One", team_size=2, faculty_name="Dr. Sample Faculty",
            faculty_designation="Assoc. Professor", final_accepted_at=now, members=sample_members,
        )
    elif template_key == "FINAL_FACULTY_ALLOCATION":
        s, t, h = build_faculty_final_allocation_email(
            faculty_name="Dr. Sample Faculty", finalization_scope="Second Year & Third Year", teams=sample_teams,
        )
    elif template_key == "FINAL_REJECTION":
        s, t, h = build_final_rejection_email(
            recipient_name="A. Student One", team_number="24CSE029", academic_year="Third Year",
            team_size=2, faculty_name="Dr. Sample Faculty", rejection_reason="Slot capacity exceeded for this batch.",
        )
    elif template_key == "FACULTY_GUIDE_CHANGED":
        s, t, h = build_faculty_guide_changed_student_email(
            student_name="A. Student One", team_number="24CSE029",
            previous_faculty_name="Dr. Previous Guide", new_faculty_name="Dr. New Guide", updated_at=now,
        )
    else:
        s, t, h = build_faculty_request_withdrawn_email(
            faculty_name="Dr. Previous Guide", team_number="24CSE029", academic_year="Third Year", updated_at=now,
        )
    return {"template_key": template_key, "subject": s, "text": t, "html": h}
