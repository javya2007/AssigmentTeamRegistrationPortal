from __future__ import annotations

from io import BytesIO
import zipfile

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from sqlalchemy.orm import Session, joinedload

from app.models import (
    Faculty,
    FacultyTeamAllocation,
    FacultyVisit,
    ProjectReview,
    ProjectTitleSubmission,
    Student,
    Team,
    TeamMember,
    WeeklyActivity,
)
from app.services.validation import resolve_team_academic_year

REPORT_FILENAMES = (
    "Registered_Students.xlsx",
    "Not_Registered_Students.xlsx",
    "Two_Member_Teams.xlsx",
    "Three_Member_Teams.xlsx",
    "Four_Member_Teams.xlsx",
    "Complete_Student_Database.xlsx",
    "Complete_Team_Details.xlsx",
)

HEADER_FILL = PatternFill(
    start_color="FF166534", end_color="FF166534", fill_type="solid"
)
EVEN_ROW_FILL = PatternFill(
    start_color="FFF0FDF4", end_color="FFF0FDF4", fill_type="solid"
)
ODD_ROW_FILL = PatternFill(
    start_color="FFFFFFFF", end_color="FFFFFFFF", fill_type="solid"
)

HEADER_FONT = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
LEADER_FONT = Font(name="Calibri", size=10, bold=True, color="0F172A")
MEMBER_FONT = Font(name="Calibri", size=10, bold=False, color="1E293B")
LINK_FONT = Font(name="Calibri", size=10, underline="single", color="1D4ED8")

THIN_SIDE = Side(border_style="thin", color="CBD5E1")
TEAM_END_SIDE = Side(border_style="medium", color="64748B")

CELL_BORDER = Border(
    left=THIN_SIDE, right=THIN_SIDE, top=THIN_SIDE, bottom=THIN_SIDE
)


def _style_header_row(ws, headers: list[str]) -> None:
    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(
            horizontal="center", vertical="center", wrap_text=True
        )
        cell.border = Border(
            left=THIN_SIDE, right=THIN_SIDE, top=THIN_SIDE, bottom=TEAM_END_SIDE
        )
    ws.row_dimensions[1].height = 28


def _autofit_columns(
    ws, col_count: int, total_rows: int, min_width: float = 11.0
) -> None:
    for col_idx in range(1, col_count + 1):
        max_len = min_width
        for row_num in range(1, total_rows + 1):
            val = ws.cell(row=row_num, column=col_idx).value
            if val is not None:
                max_len = max(max_len, min(float(len(str(val)) + 4), 52.0))
        ws.column_dimensions[get_column_letter(col_idx)].width = max_len


def _finalize_sheet(ws, col_count: int, total_rows: int) -> None:
    ws.views.sheetView[0].showGridLines = True
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(col_count)}{max(total_rows, 1)}"
    _autofit_columns(ws, col_count, max(total_rows, 1))


def _apply_hyperlink_if_url(cell) -> None:
    url_val = str(cell.value or "").strip()
    if url_val.startswith("http"):
        cell.hyperlink = url_val
        cell.font = LINK_FONT


def _to_xlsx_bytes(wb: Workbook) -> bytes:
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


TEAM_REPORT_HEADERS = [
    "Team Number",
    "Student Name",
    "Registration Number",
    "Mobile Number",
    "Email ID",
    "Gender",
    "CGPA",
    "Section",
    "GitHub Link",
    "LinkedIn Link",
]


def _write_grouped_team_sheet(ws, teams: list[Team]) -> None:
    """Populate a team worksheet matching the merged Team Number A-J template."""
    _style_header_row(ws, TEAM_REPORT_HEADERS)
    current_row = 2

    for t_idx, team in enumerate(teams):
        members_sorted = sorted(team.members, key=lambda m: m.member_order)
        if not members_sorted:
            continue
        fill = EVEN_ROW_FILL if t_idx % 2 == 0 else ODD_ROW_FILL
        team_start_row = current_row
        team_end_row = current_row + len(members_sorted) - 1

        for m_idx, m in enumerate(members_sorted):
            is_first = m_idx == 0
            is_last = m_idx == len(members_sorted) - 1
            display_name = (
                f"{m.student_name} (Leader)" if m.is_leader else m.student_name
            )
            ws.append(
                [
                    team.team_number if is_first else None,
                    display_name,
                    m.registration_number,
                    m.mobile_number,
                    m.email,
                    m.gender,
                    float(m.cgpa) if m.cgpa is not None else "Not Available",
                    m.section,
                    m.github_url,
                    m.linkedin_url,
                ]
            )
            bottom_side = TEAM_END_SIDE if is_last else THIN_SIDE
            for col_idx in range(1, len(TEAM_REPORT_HEADERS) + 1):
                cell = ws.cell(row=current_row, column=col_idx)
                cell.fill = fill
                cell.font = LEADER_FONT if col_idx == 1 or m.is_leader else MEMBER_FONT
                cell.border = Border(
                    left=THIN_SIDE, right=THIN_SIDE, top=THIN_SIDE, bottom=bottom_side
                )
                cell.alignment = Alignment(
                    horizontal="left" if col_idx in (2, 5, 9, 10) else "center",
                    vertical="center",
                )
                if col_idx == 7 and isinstance(cell.value, (int, float)):
                    from decimal import Decimal
                    dec = Decimal(str(m.cgpa)).quantize(Decimal("0.0001"))
                    cell.number_format = (
                        "0.00" if dec == dec.quantize(Decimal("0.01")) else "0.00##"
                    )
                elif col_idx in (9, 10):
                    _apply_hyperlink_if_url(cell)
            ws.row_dimensions[current_row].height = 20
            current_row += 1

        if team_end_row > team_start_row:
            ws.merge_cells(
                start_row=team_start_row,
                start_column=1,
                end_row=team_end_row,
                end_column=1,
            )
        merged_cell = ws.cell(row=team_start_row, column=1)
        merged_cell.alignment = Alignment(horizontal="center", vertical="center")
        merged_cell.font = LEADER_FONT

    _finalize_sheet(ws, len(TEAM_REPORT_HEADERS), current_row - 1)


def build_registered_students_excel_bytes(db: Session) -> bytes:
    teams = (
        db.query(Team)
        .options(joinedload(Team.members))
        .order_by(Team.team_number.asc())
        .all()
    )
    wb = Workbook()
    ws = wb.active
    ws.title = "Registered_Students"
    _write_grouped_team_sheet(ws, teams)
    return _to_xlsx_bytes(wb)


def _cgpa_excel_value_and_format(cgpa_val) -> tuple[float | str, str | None]:
    if cgpa_val is None:
        return "—", None
    from decimal import Decimal
    dec = Decimal(str(cgpa_val)).quantize(Decimal("0.0001"))
    num_fmt = "0.00" if dec == dec.quantize(Decimal("0.01")) else "0.00##"
    return float(dec), num_fmt


def build_not_registered_students_excel_bytes(db: Session) -> bytes:
    headers = [
        "S.No",
        "Registration Number",
        "Student Name",
        "Gender",
        "Section",
        "CGPA",
        "Registration Status",
    ]
    unregistered = (
        db.query(Student)
        .outerjoin(TeamMember, TeamMember.student_id == Student.id)
        .filter(TeamMember.id.is_(None))
        .order_by(Student.registration_number.asc())
        .all()
    )

    wb = Workbook()
    ws = wb.active
    ws.title = "Not_Registered_Students"
    _style_header_row(ws, headers)

    seen_regs: set[str] = set()
    row_num = 2
    serial = 1
    for s in unregistered:
        if s.registration_number in seen_regs:
            continue
        seen_regs.add(s.registration_number)
        cgpa_cell_val, cgpa_num_fmt = _cgpa_excel_value_and_format(s.cgpa)
        ws.append(
            [
                serial,
                s.registration_number,
                s.name,
                s.gender or "",
                s.section or "",
                cgpa_cell_val,
                "Not Registered",
            ]
        )
        fill = EVEN_ROW_FILL if serial % 2 == 1 else ODD_ROW_FILL
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=row_num, column=col_idx)
            cell.fill = fill
            cell.font = MEMBER_FONT
            cell.border = CELL_BORDER
            cell.alignment = Alignment(
                horizontal="left" if col_idx == 3 else "center",
                vertical="center",
            )
            if col_idx == 6 and cgpa_num_fmt is not None:
                cell.number_format = cgpa_num_fmt
        ws.row_dimensions[row_num].height = 20
        serial += 1
        row_num += 1

    _finalize_sheet(ws, len(headers), row_num - 1)
    return _to_xlsx_bytes(wb)


def build_team_size_excel_bytes(db: Session, team_size: int) -> bytes:
    teams = (
        db.query(Team)
        .options(joinedload(Team.members))
        .filter(Team.team_size == team_size)
        .order_by(Team.team_number.asc())
        .all()
    )
    wb = Workbook()
    ws = wb.active
    ws.title = f"{team_size}_Member_Teams"
    _write_grouped_team_sheet(ws, teams)
    return _to_xlsx_bytes(wb)


def build_complete_student_database_excel_bytes(db: Session) -> bytes:
    headers = [
        "S.No",
        "Registration Number",
        "Student Name",
        "Gender",
        "Section",
        "CGPA",
        "Date of Birth",
        "Registration Status",
    ]
    students = (
        db.query(Student)
        .options(joinedload(Student.team_membership))
        .order_by(Student.registration_number.asc())
        .all()
    )

    wb = Workbook()
    ws = wb.active
    ws.title = "Complete_Student_Database"
    _style_header_row(ws, headers)

    row_num = 2
    for idx, s in enumerate(students, start=1):
        status_label = "Registered" if s.team_membership is not None else "Not Registered"
        cgpa_cell_val, cgpa_num_fmt = _cgpa_excel_value_and_format(s.cgpa)
        ws.append(
            [
                idx,
                s.registration_number,
                s.name,
                s.gender or "",
                s.section or "",
                cgpa_cell_val,
                s.date_of_birth.strftime("%d/%m/%Y") if s.date_of_birth else "",
                status_label,
            ]
        )
        fill = EVEN_ROW_FILL if idx % 2 == 1 else ODD_ROW_FILL
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=row_num, column=col_idx)
            cell.fill = fill
            cell.font = MEMBER_FONT
            cell.border = CELL_BORDER
            cell.alignment = Alignment(
                horizontal="left" if col_idx == 3 else "center",
                vertical="center",
            )
            if col_idx == 6 and cgpa_num_fmt is not None:
                cell.number_format = cgpa_num_fmt
        ws.row_dimensions[row_num].height = 20
        row_num += 1

    _finalize_sheet(ws, len(headers), row_num - 1)
    return _to_xlsx_bytes(wb)


def build_complete_team_details_excel_bytes(db: Session) -> bytes:
    teams = (
        db.query(Team)
        .options(joinedload(Team.members))
        .order_by(Team.team_number.asc())
        .all()
    )
    wb = Workbook()
    ws = wb.active
    ws.title = "Complete_Team_Details"
    _write_grouped_team_sheet(ws, teams)
    return _to_xlsx_bytes(wb)


def build_portal_activity_summary_excel_bytes(db: Session) -> bytes:
    """Build a consolidated workbook for Project Titles, Weekly Activities, and Faculty Visits."""
    wb = Workbook()

    # Sheet 1: Project Titles
    ws_titles = wb.active
    ws_titles.title = "Project_Titles"
    title_headers = [
        "Team Number",
        "Academic Year",
        "Team Size",
        "Team Approval",
        "Project Title",
        "Title Status",
        "Submitted At (UTC)",
    ]
    _style_header_row(ws_titles, title_headers)
    teams = db.query(Team).order_by(Team.team_number.asc()).all()
    latest_titles_by_team: dict[int, ProjectTitleSubmission] = {}
    for sub in (
        db.query(ProjectTitleSubmission)
        .order_by(ProjectTitleSubmission.version.asc(), ProjectTitleSubmission.id.asc())
        .all()
    ):
        latest_titles_by_team[sub.team_id] = sub

    for idx, t in enumerate(teams, start=2):
        yr, _, _ = resolve_team_academic_year(t.team_number)
        latest_sub = latest_titles_by_team.get(t.id)
        row_vals = [
            t.team_number,
            yr,
            t.team_size,
            t.approval_status or "PENDING",
            latest_sub.title if latest_sub else "—",
            latest_sub.status if latest_sub else "NOT_SUBMITTED",
            t.submitted_at.strftime("%Y-%m-%d %H:%M") if t.submitted_at else "—",
        ]
        fill = EVEN_ROW_FILL if idx % 2 == 0 else ODD_ROW_FILL
        for col_idx, val in enumerate(row_vals, start=1):
            c = ws_titles.cell(row=idx, column=col_idx, value=val)
            c.fill = fill
            c.font = MEMBER_FONT
            c.border = CELL_BORDER
            c.alignment = Alignment(horizontal="left" if col_idx == 5 else "center", vertical="center")
    _finalize_sheet(ws_titles, len(title_headers), max(1, len(teams) + 1))

    # Sheet 2: Weekly Activities
    ws_acts = wb.create_sheet("Weekly_Activities")
    act_headers = [
        "Team Number",
        "Academic Year",
        "Week",
        "Activity Title",
        "Faculty Name",
        "Current Status",
        "Start Date",
        "Due Date",
        "Latest Work Summary",
    ]
    _style_header_row(ws_acts, act_headers)
    activities = (
        db.query(WeeklyActivity)
        .options(
            joinedload(WeeklyActivity.team),
            joinedload(WeeklyActivity.faculty),
            joinedload(WeeklyActivity.progress_entries),
        )
        .order_by(WeeklyActivity.due_date.asc(), WeeklyActivity.id.asc())
        .all()
    )
    for idx, act in enumerate(activities, start=2):
        team_num = act.team.team_number if act.team else "—"
        yr, _, _ = resolve_team_academic_year(team_num)
        latest = act.progress_entries[-1] if act.progress_entries else None
        row_vals = [
            team_num,
            yr,
            act.week_number,
            act.title,
            act.faculty.name if act.faculty else "—",
            latest.status if latest else "NOT_STARTED",
            act.start_date.isoformat() if act.start_date else "—",
            act.due_date.isoformat() if act.due_date else "—",
            (latest.work_summary or "—") if latest else "—",
        ]
        fill = EVEN_ROW_FILL if idx % 2 == 0 else ODD_ROW_FILL
        for col_idx, val in enumerate(row_vals, start=1):
            c = ws_acts.cell(row=idx, column=col_idx, value=val)
            c.fill = fill
            c.font = MEMBER_FONT
            c.border = CELL_BORDER
            c.alignment = Alignment(horizontal="left" if col_idx in (4, 9) else "center", vertical="center")
    _finalize_sheet(ws_acts, len(act_headers), max(1, len(activities) + 1))

    # Sheet 3: Faculty Visits
    ws_visits = wb.create_sheet("Faculty_Visits")
    visit_headers = [
        "Team Number",
        "Academic Year",
        "Faculty Name",
        "Uploaded At (UTC)",
        "GPS Status",
        "Device Latitude",
        "Device Longitude",
        "Remarks",
    ]
    _style_header_row(ws_visits, visit_headers)
    visits = (
        db.query(FacultyVisit)
        .options(joinedload(FacultyVisit.team), joinedload(FacultyVisit.faculty))
        .order_by(FacultyVisit.uploaded_at.desc())
        .all()
    )
    for idx, v in enumerate(visits, start=2):
        team_num = v.team.team_number if v.team else "—"
        yr, _, _ = resolve_team_academic_year(team_num)
        row_vals = [
            team_num,
            yr,
            v.faculty.name if v.faculty else "—",
            v.uploaded_at.strftime("%Y-%m-%d %H:%M") if v.uploaded_at else "—",
            v.gps_status,
            float(v.device_latitude) if v.device_latitude is not None else "—",
            float(v.device_longitude) if v.device_longitude is not None else "—",
            v.remarks or "—",
        ]
        fill = EVEN_ROW_FILL if idx % 2 == 0 else ODD_ROW_FILL
        for col_idx, val in enumerate(row_vals, start=1):
            c = ws_visits.cell(row=idx, column=col_idx, value=val)
            c.fill = fill
            c.font = MEMBER_FONT
            c.border = CELL_BORDER
            c.alignment = Alignment(horizontal="left" if col_idx == 8 else "center", vertical="center")
    _finalize_sheet(ws_visits, len(visit_headers), max(1, len(visits) + 1))

    return _to_xlsx_bytes(wb)


def _build_team_summary_report(
    db: Session, sheet_title: str, headers: list[str], row_builder
) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = sheet_title
    _style_header_row(ws, headers)

    teams = (
        db.query(Team)
        .options(
            joinedload(Team.members),
            joinedload(Team.faculty_allocation).joinedload(FacultyTeamAllocation.faculty),
        )
        .order_by(Team.team_number.asc())
        .all()
    )
    latest_titles: dict[int, ProjectTitleSubmission] = {}
    for sub in (
        db.query(ProjectTitleSubmission)
        .order_by(ProjectTitleSubmission.version.asc(), ProjectTitleSubmission.id.asc())
        .all()
    ):
        latest_titles[sub.team_id] = sub

    latest_reviews: dict[int, ProjectReview] = {}
    for rev in (
        db.query(ProjectReview)
        .order_by(ProjectReview.review_number.asc(), ProjectReview.id.asc())
        .all()
    ):
        latest_reviews[rev.team_id] = rev

    row_num = 2
    for t in teams:
        vals = row_builder(t, latest_titles.get(t.id), latest_reviews.get(t.id))
        if vals is None:
            continue
        fill = EVEN_ROW_FILL if row_num % 2 == 0 else ODD_ROW_FILL
        for col_idx, val in enumerate(vals, start=1):
            c = ws.cell(row=row_num, column=col_idx, value=val)
            c.fill = fill
            c.font = MEMBER_FONT
            c.border = CELL_BORDER
            c.alignment = Alignment(horizontal="left" if col_idx in (3, 4, 7) else "center", vertical="center")
        row_num += 1
    _finalize_sheet(ws, len(headers), max(1, row_num - 1))
    return _to_xlsx_bytes(wb)


def build_faculty_meeting_report_excel_bytes(db: Session) -> bytes:
    headers = [
        "Team Number",
        "Academic Year",
        "Team Leader",
        "Faculty Name",
        "Student Confirmed Meeting",
        "Faculty Meeting Status",
        "Meeting Date",
        "Next Meeting Date",
        "Meeting Remarks",
    ]

    def _row(t: Team, _title, _rev):
        alloc = t.faculty_allocation
        fac = alloc.faculty if alloc else None
        leader = next((m for m in (t.members or []) if m.is_leader), None)
        yr, _, _ = resolve_team_academic_year(t.team_number)
        return [
            t.team_number,
            yr,
            f"{leader.student_name} ({leader.registration_number})" if leader else "—",
            fac.name if fac else "Not Assigned",
            "Yes" if getattr(t, "meeting_confirmed_by_student", False) else "No",
            getattr(t, "faculty_meeting_status", "AWAITING_VERIFICATION") or "AWAITING_VERIFICATION",
            t.faculty_meeting_date.isoformat() if getattr(t, "faculty_meeting_date", None) else "—",
            t.next_meeting_date.isoformat() if getattr(t, "next_meeting_date", None) else "—",
            getattr(t, "faculty_meeting_remarks", None) or "—",
        ]

    return _build_team_summary_report(db, "Faculty_Meeting_Report", headers, _row)


def build_faculty_approval_report_excel_bytes(db: Session) -> bytes:
    headers = [
        "Team Number",
        "Academic Year",
        "Team Leader",
        "Faculty Name",
        "Approval Status",
        "Rejection Reason",
        "Allocated At (UTC)",
    ]

    def _row(t: Team, _title, _rev):
        alloc = t.faculty_allocation
        fac = alloc.faculty if alloc else None
        leader = next((m for m in (t.members or []) if m.is_leader), None)
        yr, _, _ = resolve_team_academic_year(t.team_number)
        return [
            t.team_number,
            yr,
            f"{leader.student_name} ({leader.registration_number})" if leader else "—",
            fac.name if fac else "Not Assigned",
            t.approval_status or "PENDING",
            t.rejection_reason or "—",
            alloc.allocated_at.strftime("%Y-%m-%d %H:%M") if alloc and alloc.allocated_at else "—",
        ]

    return _build_team_summary_report(db, "Faculty_Approval_Report", headers, _row)


def build_project_progress_report_excel_bytes(db: Session) -> bytes:
    headers = [
        "Team Number",
        "Academic Year",
        "Team Leader",
        "Faculty Name",
        "Project Title",
        "Title Status",
        "Latest Review Stage",
        "Progress %",
    ]

    def _row(t: Team, title: ProjectTitleSubmission | None, rev: ProjectReview | None):
        alloc = t.faculty_allocation
        fac = alloc.faculty if alloc else None
        leader = next((m for m in (t.members or []) if m.is_leader), None)
        yr, _, _ = resolve_team_academic_year(t.team_number)
        return [
            t.team_number,
            yr,
            f"{leader.student_name} ({leader.registration_number})" if leader else "—",
            fac.name if fac else "Not Assigned",
            title.title if title else "—",
            title.status if title else "NOT_SUBMITTED",
            rev.review_stage if rev else "No Reviews",
            f"{rev.progress_percentage}%" if rev else "0%",
        ]

    return _build_team_summary_report(db, "Project_Progress_Report", headers, _row)


def build_faculty_allocation_report_excel_bytes(db: Session) -> bytes:
    headers = [
        "Faculty Name",
        "Department",
        "Team Number",
        "Academic Year",
        "Team Leader",
        "Team Size",
        "Approval Status",
    ]

    def _row(t: Team, _title, _rev):
        alloc = t.faculty_allocation
        if not alloc or not alloc.faculty:
            return None
        fac = alloc.faculty
        leader = next((m for m in (t.members or []) if m.is_leader), None)
        yr, _, _ = resolve_team_academic_year(t.team_number)
        return [
            fac.name,
            fac.department or "CSE",
            t.team_number,
            yr,
            f"{leader.student_name} ({leader.registration_number})" if leader else "—",
            t.team_size,
            t.approval_status or "PENDING",
        ]

    return _build_team_summary_report(db, "Faculty_Team_Allocations", headers, _row)


REPORT_BUILDERS = {
    "Registered_Students.xlsx": build_registered_students_excel_bytes,
    "Not_Registered_Students.xlsx": build_not_registered_students_excel_bytes,
    "Two_Member_Teams.xlsx": lambda db: build_team_size_excel_bytes(db, 2),
    "Three_Member_Teams.xlsx": lambda db: build_team_size_excel_bytes(db, 3),
    "Four_Member_Teams.xlsx": lambda db: build_team_size_excel_bytes(db, 4),
    "Complete_Student_Database.xlsx": build_complete_student_database_excel_bytes,
    "Complete_Team_Details.xlsx": build_complete_team_details_excel_bytes,
    "Portal_Activity_Summary.xlsx": build_portal_activity_summary_excel_bytes,
    "Faculty_Meeting_Report.xlsx": build_faculty_meeting_report_excel_bytes,
    "Faculty_Approval_Report.xlsx": build_faculty_approval_report_excel_bytes,
    "Project_Progress_Report.xlsx": build_project_progress_report_excel_bytes,
    "Faculty_Wise_Team_Allocation_Report.xlsx": build_faculty_allocation_report_excel_bytes,
}


def build_report_bytes(db: Session, report_name: str) -> bytes:
    builder = REPORT_BUILDERS.get(report_name)
    if builder is None:
        raise ValueError(f"Unknown report '{report_name}'.")
    return builder(db)


def build_all_reports_zip(db: Session) -> bytes:
    zip_buffer = BytesIO()
    with zipfile.ZipFile(zip_buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for filename in REPORT_FILENAMES:
            zf.writestr(filename, build_report_bytes(db, filename))
    return zip_buffer.getvalue()
