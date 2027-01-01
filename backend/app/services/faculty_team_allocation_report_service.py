from __future__ import annotations

from datetime import datetime, timezone
from io import BytesIO
from typing import Any

from fpdf import FPDF
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models import Faculty, FacultyTeamAllocation, Team, TeamEvaluation
from app.services.validation import resolve_team_academic_year

YEAR_II_II = "II-II"
YEAR_III_II = "III-II"

HEADERS = [
    "Faculty Name",
    "Team Number",
    "Academic Year",
    "Section",
    "Team Size",
    "Registration Number",
    "Student Name",
    "Gender",
    "Faculty Approval Status",
    "Rejection Reason",
    "Faculty Remarks",
]

UNALLOC_HEADERS = [
    "Team Number",
    "Academic Year",
    "Section",
    "Team Size",
    "Registration Number",
    "Student Name",
    "Gender",
    "Faculty Approval Status",
    "Rejection Reason",
    "Faculty Remarks",
]

TITLE_FILL = PatternFill(start_color="FFE2E8F0", end_color="FFE2E8F0", fill_type="solid")
HEADER_FILL = PatternFill(start_color="FF010D47", end_color="FF010D47", fill_type="solid")
FACULTY_FILL_EVEN = PatternFill(start_color="FFF8FAFC", end_color="FFF8FAFC", fill_type="solid")
FACULTY_FILL_ODD = PatternFill(start_color="FFFFFFFF", end_color="FFFFFFFF", fill_type="solid")
APPROVED_FILL = PatternFill(start_color="FFDCFCE7", end_color="FFDCFCE7", fill_type="solid")
REJECTED_FILL = PatternFill(start_color="FFFEE2E2", end_color="FFFEE2E2", fill_type="solid")
PENDING_FILL = PatternFill(start_color="FFFEF3C7", end_color="FFFEF3C7", fill_type="solid")
TITLE_FONT = Font(name="Calibri", size=12, bold=True, color="010D47")
HEADER_FONT = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
FACULTY_FONT = Font(name="Calibri", size=10, bold=True, color="010D47")
TEAM_FONT = Font(name="Calibri", size=10, bold=True, color="0F172A")
BODY_FONT = Font(name="Calibri", size=10, color="0F172A")
APPROVED_FONT = Font(name="Calibri", size=10, bold=True, color="166534")
REJECTED_FONT = Font(name="Calibri", size=10, bold=True, color="991B1B")
PENDING_FONT = Font(name="Calibri", size=10, bold=True, color="92400E")
THIN_SIDE = Side(border_style="thin", color="CBD5E1")
GROUP_BOTTOM_SIDE = Side(border_style="medium", color="64748B")
CELL_BORDER = Border(left=THIN_SIDE, right=THIN_SIDE, top=THIN_SIDE, bottom=THIN_SIDE)


def _format_approval_status(raw_status: str | None) -> str:
    val = (raw_status or "PENDING").strip().upper()
    if val == "APPROVED":
        return "Approved"
    if val == "REJECTED":
        return "Rejected"
    return "Pending"


def _status_style(status_label: str) -> tuple[PatternFill, Font]:
    if status_label == "Approved":
        return APPROVED_FILL, APPROVED_FONT
    if status_label == "Rejected":
        return REJECTED_FILL, REJECTED_FONT
    return PENDING_FILL, PENDING_FONT


def _normalize_academic_year_filter(raw: str | None) -> str | None:
    if not raw:
        return None
    val = raw.strip().lower()
    if val in ("", "all", "both", "all years"):
        return None
    if val in ("ii-ii", "ii year", "second year", "25cse", "2nd year"):
        return YEAR_II_II
    if val in ("iii-ii", "iii year", "third year", "24cse", "3rd year"):
        return YEAR_III_II
    return None


def _resolve_team_year_code(team: Team) -> str:
    yr_label, is_known, _ = resolve_team_academic_year(team.team_number)
    if is_known:
        return YEAR_II_II if yr_label == "Second Year" else YEAR_III_II
    leader = getattr(team, "leader", None)
    if leader is not None:
        sem = (leader.semester or "").strip().upper()
        yr = (leader.year or "").strip().lower()
        if sem == "II-II" or yr == "ii year":
            return YEAR_II_II
        if sem == "III-II" or yr == "iii year":
            return YEAR_III_II
    return YEAR_III_II


def _serialize_team(
    team: Team, year_code: str, eval_remarks_map: dict[int, str] | None = None
) -> dict[str, Any]:
    members_sorted = sorted(team.members or [], key=lambda m: m.member_order)
    members_list = [
        {
            "student_name": m.student_name or "",
            "registration_number": m.registration_number or "",
            "gender": m.gender or "",
            "section": m.section or "",
            "academic_year": year_code,
            "is_leader": bool(m.is_leader),
        }
        for m in members_sorted
    ]
    approval_label = _format_approval_status(getattr(team, "approval_status", None))
    rejection_reason = (getattr(team, "rejection_reason", None) or "").strip()
    remark_parts: list[str] = []
    meeting_rem = (getattr(team, "faculty_meeting_remarks", None) or "").strip()
    if meeting_rem:
        remark_parts.append(meeting_rem)
    eval_rem = ((eval_remarks_map or {}).get(team.id) or "").strip()
    if eval_rem and eval_rem not in remark_parts:
        remark_parts.append(eval_rem)
    return {
        "team_id": team.id,
        "team_number": team.team_number,
        "team_size": int(team.team_size or len(members_list) or 0),
        "academic_year": year_code,
        "approval_status": approval_label,
        "rejection_reason": rejection_reason,
        "faculty_remarks": " | ".join(remark_parts),
        "members": members_list,
    }


def _team_matches_search(team_dict: dict[str, Any], faculty_name: str, q: str) -> bool:
    if not q:
        return True
    if q in (faculty_name or "").lower():
        return True
    if q in (team_dict.get("team_number") or "").lower():
        return True
    for m in team_dict.get("members") or []:
        if q in (m.get("registration_number") or "").lower():
            return True
    return False


def _group_allocated(
    items: list[tuple[Faculty, dict[str, Any]]],
    *,
    faculty_id: int | None = None,
    q: str = "",
) -> list[dict[str, Any]]:
    grouped: dict[int, dict[str, Any]] = {}
    for fac, team_dict in items:
        if faculty_id is not None and fac.id != faculty_id:
            continue
        if not _team_matches_search(team_dict, fac.name, q):
            continue
        entry = grouped.get(fac.id)
        if entry is None:
            entry = {
                "faculty_id": fac.id,
                "faculty_code": fac.faculty_code,
                "faculty_name": fac.name,
                "designation": fac.designation or "Faculty",
                "serial": int(fac.original_serial_number or 0),
                "teams": [],
                "total_students": 0,
            }
            grouped[fac.id] = entry
        entry["teams"].append(team_dict)
        entry["total_students"] += max(len(team_dict["members"]), 0)

    out = list(grouped.values())
    out.sort(key=lambda g: (g["serial"], g["faculty_name"].lower(), g["faculty_id"]))
    for g in out:
        g["teams"].sort(key=lambda t: t["team_number"])
        g["total_teams"] = len(g["teams"])
    return out


def get_faculty_team_allocation_report(
    db: Session,
    *,
    academic_year: str | None = None,
    faculty_id: int | None = None,
    search: str | None = None,
) -> dict[str, Any]:
    year_filter = _normalize_academic_year_filter(academic_year)
    q = (search or "").strip().lower()

    faculties = (
        db.query(Faculty)
        .order_by(Faculty.original_serial_number.asc(), Faculty.name.asc())
        .all()
    )
    teams = (
        db.query(Team)
        .options(
            joinedload(Team.leader),
            selectinload(Team.members),
            joinedload(Team.faculty_allocation).joinedload(FacultyTeamAllocation.faculty),
        )
        .order_by(Team.team_number.asc())
        .all()
    )

    eval_remarks_map = {
        int(tid): str(rem or "")
        for tid, rem in db.query(TeamEvaluation.team_id, TeamEvaluation.evaluation_remarks).all()
        if rem
    }

    alloc_ii: list[tuple[Faculty, dict[str, Any]]] = []
    alloc_iii: list[tuple[Faculty, dict[str, Any]]] = []
    unalloc_ii: list[dict[str, Any]] = []
    unalloc_iii: list[dict[str, Any]] = []

    for team in teams:
        yc = _resolve_team_year_code(team)
        td = _serialize_team(team, yc, eval_remarks_map)
        alloc = team.faculty_allocation
        if alloc is not None and alloc.faculty is not None:
            if yc == YEAR_II_II:
                alloc_ii.append((alloc.faculty, td))
            else:
                alloc_iii.append((alloc.faculty, td))
        else:
            if faculty_id is None and _team_matches_search(td, "", q):
                if yc == YEAR_II_II:
                    unalloc_ii.append(td)
                else:
                    unalloc_iii.append(td)

    groups_ii = (
        _group_allocated(alloc_ii, faculty_id=faculty_id, q=q)
        if year_filter in (None, YEAR_II_II)
        else []
    )
    groups_iii = (
        _group_allocated(alloc_iii, faculty_id=faculty_id, q=q)
        if year_filter in (None, YEAR_III_II)
        else []
    )
    final_unalloc_ii = unalloc_ii if year_filter in (None, YEAR_II_II) else []
    final_unalloc_iii = unalloc_iii if year_filter in (None, YEAR_III_II) else []

    def _stats(groups: list[dict[str, Any]], unalloc: list[dict[str, Any]]) -> dict[str, int]:
        alloc_teams = sum(g["total_teams"] for g in groups)
        alloc_students = sum(g["total_students"] for g in groups)
        unalloc_students = sum(len(t["members"]) for t in unalloc)
        return {
            "allocated_faculties": len(groups),
            "allocated_teams": alloc_teams,
            "allocated_students": alloc_students,
            "unallocated_teams": len(unalloc),
            "unallocated_students": unalloc_students,
            "total_teams": alloc_teams + len(unalloc),
        }

    return {
        "filters": {
            "academic_year": year_filter or "ALL",
            "faculty_id": faculty_id,
            "search": (search or "").strip(),
        },
        "faculty_options": [
            {"id": f.id, "name": f.name, "faculty_code": f.faculty_code}
            for f in faculties
        ],
        "ii_ii": {
            "label": "II-II (Second Year · 25CSE)",
            "summary": _stats(groups_ii, final_unalloc_ii),
            "faculty_groups": groups_ii,
            "unallocated_teams": final_unalloc_ii,
        },
        "iii_ii": {
            "label": "III-II (Third Year · 24CSE)",
            "summary": _stats(groups_iii, final_unalloc_iii),
            "faculty_groups": groups_iii,
            "unallocated_teams": final_unalloc_iii,
        },
    }


def _apply_merged_border(ws, start_row: int, end_row: int, col: int, *, bottom_side: Side) -> None:
    for r in range(start_row, end_row + 1):
        c = ws.cell(row=r, column=col)
        c.border = Border(
            left=THIN_SIDE,
            right=THIN_SIDE,
            top=THIN_SIDE,
            bottom=bottom_side if r == end_row else THIN_SIDE,
        )


def _write_allocated_sheet(wb: Workbook, title: str, groups: list[dict[str, Any]]) -> None:
    ws = wb.create_sheet(title=title[:31])
    gen_ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(HEADERS))
    banner = ws.cell(
        row=1,
        column=1,
        value=f"RGMCET - {title}   |   Generated: {gen_ts}",
    )
    banner.fill = TITLE_FILL
    banner.font = TITLE_FONT
    banner.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 24

    ws.append(HEADERS)
    for col_idx in range(1, len(HEADERS) + 1):
        cell = ws.cell(row=2, column=col_idx)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.border = CELL_BORDER
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[2].height = 28

    row_cursor = 3
    for g_idx, grp in enumerate(groups):
        fill = FACULTY_FILL_EVEN if g_idx % 2 == 0 else FACULTY_FILL_ODD
        fac_start = row_cursor
        for team in grp["teams"]:
            members = team["members"] or [
                {
                    "student_name": "",
                    "registration_number": "",
                    "gender": "",
                    "section": "",
                    "academic_year": team["academic_year"],
                }
            ]
            st_label = team.get("approval_status", "Pending")
            st_fill, st_font = _status_style(st_label)
            rej_text = team.get("rejection_reason", "")
            rem_text = team.get("faculty_remarks", "")
            team_start = row_cursor
            for m in members:
                ws.cell(row=row_cursor, column=1, value=grp["faculty_name"]).fill = fill
                ws.cell(row=row_cursor, column=2, value=team["team_number"]).fill = fill
                c_yr = ws.cell(row=row_cursor, column=3, value=m["academic_year"])
                c_sec = ws.cell(row=row_cursor, column=4, value=m["section"])
                c_sz = ws.cell(row=row_cursor, column=5, value=f"{team['team_size']}P")
                c_reg = ws.cell(row=row_cursor, column=6, value=m["registration_number"])
                c_name = ws.cell(row=row_cursor, column=7, value=m["student_name"])
                c_gen = ws.cell(row=row_cursor, column=8, value=m["gender"])
                c_st = ws.cell(row=row_cursor, column=9, value=st_label)
                c_rej = ws.cell(row=row_cursor, column=10, value=rej_text)
                c_rem = ws.cell(row=row_cursor, column=11, value=rem_text)
                for col_i, c in (
                    (3, c_yr), (4, c_sec), (5, c_sz), (6, c_reg), (7, c_name), (8, c_gen)
                ):
                    c.fill = fill
                    c.font = BODY_FONT
                    c.border = CELL_BORDER
                    c.alignment = Alignment(
                        horizontal="left" if col_i == 7 else "center",
                        vertical="center",
                        wrap_text=True,
                    )
                c_st.fill = st_fill
                c_st.font = st_font
                c_st.border = CELL_BORDER
                c_st.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                for c_txt in (c_rej, c_rem):
                    c_txt.fill = fill
                    c_txt.font = BODY_FONT
                    c_txt.border = CELL_BORDER
                    c_txt.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
                row_cursor += 1
            team_end = row_cursor - 1
            # Merge Team Number (2), Team Size (5), Status (9), Rejection Reason (10), Faculty Remarks (11)
            for merge_col in (2, 5, 9, 10, 11):
                if team_end > team_start:
                    ws.merge_cells(
                        start_row=team_start,
                        start_column=merge_col,
                        end_row=team_end,
                        end_column=merge_col,
                    )
                _apply_merged_border(ws, team_start, team_end, merge_col, bottom_side=THIN_SIDE)
            ws.cell(row=team_start, column=2).font = TEAM_FONT
            ws.cell(row=team_start, column=2).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            ws.cell(row=team_start, column=5).font = TEAM_FONT
            ws.cell(row=team_start, column=5).alignment = Alignment(horizontal="center", vertical="center")
            ws.cell(row=team_start, column=9).fill = st_fill
            ws.cell(row=team_start, column=9).font = st_font
            ws.cell(row=team_start, column=9).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

        fac_end = row_cursor - 1
        if fac_end >= fac_start:
            if fac_end > fac_start:
                ws.merge_cells(start_row=fac_start, start_column=1, end_row=fac_end, end_column=1)
            c_fac = ws.cell(row=fac_start, column=1)
            c_fac.value = grp["faculty_name"]
            c_fac.fill = fill
            c_fac.font = FACULTY_FONT
            c_fac.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            for col_i in range(1, len(HEADERS) + 1):
                _apply_merged_border(ws, fac_start, fac_end, col_i, bottom_side=GROUP_BOTTOM_SIDE)

    # Auto-adjust column widths from headers and content
    for col_idx, h in enumerate(HEADERS, start=1):
        max_len = len(str(h))
        for r_i in range(3, min(row_cursor, 400)):
            val = ws.cell(row=r_i, column=col_idx).value
            if val is not None:
                max_len = max(max_len, min(42, len(str(val))))
        ws.column_dimensions[get_column_letter(col_idx)].width = max(11, min(44, max_len + 4))
    ws.freeze_panes = "A3"
    ws.auto_filter.ref = f"A2:{get_column_letter(len(HEADERS))}{max(2, row_cursor - 1)}"
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0


def _write_unallocated_sheet(wb: Workbook, title: str, teams: list[dict[str, Any]]) -> None:
    ws = wb.create_sheet(title=title[:31])
    gen_ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(UNALLOC_HEADERS))
    banner = ws.cell(row=1, column=1, value=f"RGMCET - {title}   |   Generated: {gen_ts}")
    banner.fill = TITLE_FILL
    banner.font = TITLE_FONT
    banner.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 24

    ws.append(UNALLOC_HEADERS)
    for col_idx in range(1, len(UNALLOC_HEADERS) + 1):
        cell = ws.cell(row=2, column=col_idx)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.border = CELL_BORDER
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[2].height = 28

    row_cursor = 3
    for t_idx, team in enumerate(teams):
        fill = FACULTY_FILL_EVEN if t_idx % 2 == 0 else FACULTY_FILL_ODD
        members = team["members"] or [
            {
                "student_name": "",
                "registration_number": "",
                "gender": "",
                "section": "",
                "academic_year": team["academic_year"],
            }
        ]
        st_label = team.get("approval_status", "Pending")
        st_fill, st_font = _status_style(st_label)
        team_start = row_cursor
        for m in members:
            vals = [
                team["team_number"],
                m["academic_year"],
                m["section"],
                f"{team['team_size']}P",
                m["registration_number"],
                m["student_name"],
                m["gender"],
                st_label,
                team.get("rejection_reason", ""),
                team.get("faculty_remarks", ""),
            ]
            for col_i, val in enumerate(vals, start=1):
                c = ws.cell(row=row_cursor, column=col_i, value=val)
                if col_i == 8:
                    c.fill = st_fill
                    c.font = st_font
                else:
                    c.fill = fill
                    c.font = TEAM_FONT if col_i in (1, 4) else BODY_FONT
                c.border = CELL_BORDER
                c.alignment = Alignment(
                    horizontal="left" if col_i in (6, 9, 10) else "center",
                    vertical="center",
                    wrap_text=True,
                )
            row_cursor += 1
        team_end = row_cursor - 1
        for merge_col in (1, 4, 8, 9, 10):
            if team_end > team_start:
                ws.merge_cells(start_row=team_start, start_column=merge_col, end_row=team_end, end_column=merge_col)
        for col_i in range(1, len(UNALLOC_HEADERS) + 1):
            _apply_merged_border(ws, team_start, team_end, col_i, bottom_side=GROUP_BOTTOM_SIDE)

    for col_idx, h in enumerate(UNALLOC_HEADERS, start=1):
        max_len = len(str(h))
        for r_i in range(3, min(row_cursor, 400)):
            val = ws.cell(row=r_i, column=col_idx).value
            if val is not None:
                max_len = max(max_len, min(42, len(str(val))))
        ws.column_dimensions[get_column_letter(col_idx)].width = max(11, min(44, max_len + 4))
    ws.freeze_panes = "A3"
    ws.auto_filter.ref = f"A2:{get_column_letter(len(UNALLOC_HEADERS))}{max(2, row_cursor - 1)}"
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0


def build_faculty_team_allocation_excel(
    db: Session,
    *,
    academic_year: str | None = None,
    faculty_id: int | None = None,
    search: str | None = None,
) -> bytes:
    data = get_faculty_team_allocation_report(
        db, academic_year=academic_year, faculty_id=faculty_id, search=search
    )
    year_filter = _normalize_academic_year_filter(academic_year)
    wb = Workbook()
    default_ws = wb.active

    if year_filter in (None, YEAR_II_II):
        _write_allocated_sheet(wb, "II-II Allocated Teams", data["ii_ii"]["faculty_groups"])
    if year_filter in (None, YEAR_III_II):
        _write_allocated_sheet(wb, "III-II Allocated Teams", data["iii_ii"]["faculty_groups"])
    if year_filter in (None, YEAR_II_II):
        _write_unallocated_sheet(wb, "Unallocated II-II Teams", data["ii_ii"]["unallocated_teams"])
    if year_filter in (None, YEAR_III_II):
        _write_unallocated_sheet(wb, "Unallocated III-II Teams", data["iii_ii"]["unallocated_teams"])

    wb.remove(default_ws)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _pdf_safe(value: Any) -> str:
    text = str(value if value is not None else "")
    return text.encode("latin-1", "replace").decode("latin-1")


class _AllocationPDF(FPDF):
    def header(self) -> None:
        self.set_font("Helvetica", "B", 12)
        self.set_text_color(1, 13, 71)
        self.cell(0, 7, "RGMCET - Faculty-Wise Team Allocation Report", align="C", new_x="LMARGIN", new_y="NEXT")
        self.ln(1)

    def footer(self) -> None:
        self.set_y(-12)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(100, 116, 139)
        self.cell(0, 8, f"Page {self.page_no()}/{{nb}}", align="C")


def _pdf_draw_header(pdf: FPDF, headers: list[str], widths: list[float]) -> None:
    pdf.set_fill_color(1, 13, 71)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 8)
    for h, w in zip(headers, widths):
        pdf.cell(w, 7, _pdf_safe(h), border=1, align="C", fill=True)
    pdf.ln(7)
    pdf.set_text_color(15, 23, 42)


def _pdf_draw_merged_cell(
    pdf: FPDF,
    x: float,
    y: float,
    w: float,
    h: float,
    text: str,
    *,
    bold: bool = False,
    align: str = "C",
    fill_rgb: tuple[int, int, int] = (255, 255, 255),
) -> None:
    pdf.set_fill_color(*fill_rgb)
    pdf.set_draw_color(148, 163, 184)
    pdf.rect(x, y, w, h, style="DF")
    pdf.set_font("Helvetica", "B" if bold else "", 7.5)
    safe = _pdf_safe(text)
    max_chars = max(8, int(w / 1.7))
    if len(safe) > max_chars:
        lines = [safe[i : i + max_chars] for i in range(0, len(safe), max_chars)][:3]
    else:
        lines = [safe]
    line_h = 3.5
    text_block_h = len(lines) * line_h
    start_y = y + max(0.5, (h - text_block_h) / 2)
    for i, ln in enumerate(lines):
        pdf.set_xy(x + 1, start_y + i * line_h)
        pdf.cell(w - 2, line_h, ln, border=0, align=align)


def _render_pdf_allocated_section(pdf: FPDF, title: str, groups: list[dict[str, Any]]) -> None:
    # Landscape A4 printable width = 297 - 20 = 277 mm
    widths = [38.0, 20.0, 15.0, 12.0, 12.0, 24.0, 42.0, 14.0, 19.0, 40.0, 40.0]  # sum=276
    row_h = 6.0
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 11)
    pdf.set_text_color(1, 13, 71)
    pdf.cell(0, 7, _pdf_safe(title), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)
    _pdf_draw_header(pdf, HEADERS, widths)

    if not groups:
        pdf.set_font("Helvetica", "I", 9)
        pdf.cell(sum(widths), 8, "No allocated teams in this section.", border=1, align="C")
        return

    x0 = pdf.l_margin
    for g_idx, grp in enumerate(groups):
        fill_rgb = (248, 250, 252) if g_idx % 2 == 0 else (255, 255, 255)
        fac_name = grp["faculty_name"]

        teams = grp["teams"]
        t_idx = 0
        while t_idx < len(teams):
            if pdf.get_y() + row_h * max(1, len(teams[t_idx]["members"])) > pdf.h - 16:
                pdf.add_page()
                pdf.set_font("Helvetica", "B", 10)
                pdf.set_text_color(1, 13, 71)
                pdf.cell(0, 6, _pdf_safe(f"{title} (continued)"), new_x="LMARGIN", new_y="NEXT")
                _pdf_draw_header(pdf, HEADERS, widths)

            fac_y_start = pdf.get_y()
            fac_page_height = 0.0
            while t_idx < len(teams):
                team = teams[t_idx]
                members = team["members"] or [
                    {"student_name": "", "registration_number": "", "gender": "", "section": "", "academic_year": team["academic_year"]}
                ]
                team_h = row_h * len(members)
                if fac_page_height > 0 and (pdf.get_y() + team_h > pdf.h - 16):
                    break

                team_y = pdf.get_y()
                st_label = team.get("approval_status", "Pending")
                st_rgb = (220, 252, 231) if st_label == "Approved" else ((254, 226, 226) if st_label == "Rejected" else (254, 243, 199))
                _pdf_draw_merged_cell(pdf, x0 + widths[0], team_y, widths[1], team_h, team["team_number"], bold=True, align="C", fill_rgb=fill_rgb)
                _pdf_draw_merged_cell(pdf, x0 + sum(widths[:4]), team_y, widths[4], team_h, f"{team['team_size']}P", bold=True, align="C", fill_rgb=fill_rgb)
                _pdf_draw_merged_cell(pdf, x0 + sum(widths[:8]), team_y, widths[8], team_h, st_label, bold=True, align="C", fill_rgb=st_rgb)
                _pdf_draw_merged_cell(pdf, x0 + sum(widths[:9]), team_y, widths[9], team_h, team.get("rejection_reason", ""), align="L", fill_rgb=fill_rgb)
                _pdf_draw_merged_cell(pdf, x0 + sum(widths[:10]), team_y, widths[10], team_h, team.get("faculty_remarks", ""), align="L", fill_rgb=fill_rgb)
                for m_idx, m in enumerate(members):
                    my = team_y + m_idx * row_h
                    pdf.set_fill_color(*fill_rgb)
                    pdf.set_draw_color(203, 213, 225)
                    pdf.set_font("Helvetica", "", 7.0)
                    for cx_off, cw, cval, calign in [
                        (sum(widths[:2]), widths[2], m["academic_year"], "C"),
                        (sum(widths[:3]), widths[3], m["section"], "C"),
                        (sum(widths[:5]), widths[5], m["registration_number"], "C"),
                        (sum(widths[:6]), widths[6], m["student_name"], "L"),
                        (sum(widths[:7]), widths[7], m["gender"], "C"),
                    ]:
                        pdf.set_xy(x0 + cx_off, my)
                        pdf.cell(cw, row_h, _pdf_safe(cval)[:28], border=1, align=calign, fill=True)

                pdf.set_xy(x0, team_y + team_h)
                fac_page_height += team_h
                t_idx += 1

            _pdf_draw_merged_cell(pdf, x0, fac_y_start, widths[0], fac_page_height, fac_name, bold=True, align="L", fill_rgb=fill_rgb)
            pdf.set_xy(x0, fac_y_start + fac_page_height)


def _render_pdf_unallocated_section(pdf: FPDF, title: str, teams: list[dict[str, Any]]) -> None:
    widths = [24.0, 18.0, 14.0, 14.0, 28.0, 50.0, 16.0, 22.0, 44.0, 44.0]  # sum=274
    row_h = 6.0
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 11)
    pdf.set_text_color(1, 13, 71)
    pdf.cell(0, 7, _pdf_safe(title), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)
    _pdf_draw_header(pdf, UNALLOC_HEADERS, widths)

    if not teams:
        pdf.set_font("Helvetica", "I", 9)
        pdf.cell(sum(widths), 8, "No unallocated teams in this section.", border=1, align="C")
        return

    x0 = pdf.l_margin
    for t_idx, team in enumerate(teams):
        fill_rgb = (248, 250, 252) if t_idx % 2 == 0 else (255, 255, 255)
        members = team["members"] or [
            {"student_name": "", "registration_number": "", "gender": "", "section": "", "academic_year": team["academic_year"]}
        ]
        team_h = row_h * len(members)
        if pdf.get_y() + team_h > pdf.h - 16:
            pdf.add_page()
            _pdf_draw_header(pdf, UNALLOC_HEADERS, widths)
        team_y = pdf.get_y()
        st_label = team.get("approval_status", "Pending")
        st_rgb = (220, 252, 231) if st_label == "Approved" else ((254, 226, 226) if st_label == "Rejected" else (254, 243, 199))
        _pdf_draw_merged_cell(pdf, x0, team_y, widths[0], team_h, team["team_number"], bold=True, align="C", fill_rgb=fill_rgb)
        _pdf_draw_merged_cell(pdf, x0 + sum(widths[:3]), team_y, widths[3], team_h, f"{team['team_size']}P", bold=True, align="C", fill_rgb=fill_rgb)
        _pdf_draw_merged_cell(pdf, x0 + sum(widths[:7]), team_y, widths[7], team_h, st_label, bold=True, align="C", fill_rgb=st_rgb)
        _pdf_draw_merged_cell(pdf, x0 + sum(widths[:8]), team_y, widths[8], team_h, team.get("rejection_reason", ""), align="L", fill_rgb=fill_rgb)
        _pdf_draw_merged_cell(pdf, x0 + sum(widths[:9]), team_y, widths[9], team_h, team.get("faculty_remarks", ""), align="L", fill_rgb=fill_rgb)
        for m_idx, m in enumerate(members):
            my = team_y + m_idx * row_h
            pdf.set_fill_color(*fill_rgb)
            pdf.set_draw_color(203, 213, 225)
            pdf.set_font("Helvetica", "", 7.0)
            for cx_off, cw, cval, calign in [
                (widths[0], widths[1], m["academic_year"], "C"),
                (sum(widths[:2]), widths[2], m["section"], "C"),
                (sum(widths[:4]), widths[4], m["registration_number"], "C"),
                (sum(widths[:5]), widths[5], m["student_name"], "L"),
                (sum(widths[:6]), widths[6], m["gender"], "C"),
            ]:
                pdf.set_xy(x0 + cx_off, my)
                pdf.cell(cw, row_h, _pdf_safe(cval)[:32], border=1, align=calign, fill=True)
        pdf.set_xy(x0, team_y + team_h)


def build_faculty_team_allocation_pdf(
    db: Session,
    *,
    academic_year: str | None = None,
    faculty_id: int | None = None,
    search: str | None = None,
) -> bytes:
    data = get_faculty_team_allocation_report(
        db, academic_year=academic_year, faculty_id=faculty_id, search=search
    )
    year_filter = _normalize_academic_year_filter(academic_year)

    pdf = _AllocationPDF(orientation="L", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=False, margin=14)
    pdf.alias_nb_pages()

    if year_filter in (None, YEAR_II_II):
        _render_pdf_allocated_section(
            pdf, "II-II (Second Year / 25CSE) - Faculty-Wise Team Allocation", data["ii_ii"]["faculty_groups"]
        )
    if year_filter in (None, YEAR_III_II):
        _render_pdf_allocated_section(
            pdf, "III-II (Third Year / 24CSE) - Faculty-Wise Team Allocation", data["iii_ii"]["faculty_groups"]
        )
    if year_filter in (None, YEAR_II_II):
        _render_pdf_unallocated_section(
            pdf, "Unallocated Teams - II-II (Second Year / 25CSE)", data["ii_ii"]["unallocated_teams"]
        )
    if year_filter in (None, YEAR_III_II):
        _render_pdf_unallocated_section(
            pdf, "Unallocated Teams - III-II (Third Year / 24CSE)", data["iii_ii"]["unallocated_teams"]
        )

    return bytes(pdf.output())
