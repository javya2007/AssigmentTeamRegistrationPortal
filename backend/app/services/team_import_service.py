from __future__ import annotations

import csv
from decimal import Decimal
from io import BytesIO, StringIO
import re
from typing import Any

from openpyxl import load_workbook
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.cache import cache_delete
from app.models import (
    Admin,
    AllocationHistory,
    Faculty,
    FacultyTeamAllocation,
    Student,
    StudentImportLog,
    Team,
    TeamCounter,
    TeamMember,
    TermsAcceptance,
)
from app.schemas import (
    TeamImportErrorRow,
    TeamImportPreviewItem,
    TeamImportResponse,
)
from app.services.validation import (
    MOBILE_REGEX,
    REG_NO_REGEX,
    SECTION_REGEX,
    TEAM_BATCH_COUNTER_KEY,
    TEAM_BATCH_PREFIX,
    build_terms_confirmation_text,
    get_group_for_section,
    is_valid_email,
    normalize_email,
    normalize_github_url,
    normalize_linkedin_url,
    normalize_mobile,
    normalize_name,
    normalize_reg_no,
    validate_cgpa_value,
)

TEAM_HEADER_ALIASES: dict[str, str] = {
    "team_number": "team_number",
    "team_no": "team_number",
    "team_id": "team_number",
    "batch_number": "team_number",
    "batch_no": "team_number",
    "student_name": "student_name",
    "name": "student_name",
    "member_name": "student_name",
    "registration_number": "registration_number",
    "reg_no": "registration_number",
    "regno": "registration_number",
    "regd_no": "registration_number",
    "htno": "registration_number",
    "roll_no": "registration_number",
    "mobile_number": "mobile_number",
    "mobile": "mobile_number",
    "phone": "mobile_number",
    "email_id": "email",
    "email": "email",
    "gender": "gender",
    "cgpa": "cgpa",
    "section": "section",
    "sec": "section",
    "github_link": "github_url",
    "github_url": "github_url",
    "github": "github_url",
    "linkedin_link": "linkedin_url",
    "linkedin_url": "linkedin_url",
    "linkedin": "linkedin_url",
    "faculty": "faculty",
    "faculty_name": "faculty",
    "faculty_guide": "faculty",
    "guide": "faculty",
    "mentor": "faculty",
    "faculty_code": "faculty_code",
}

LEADER_TAG_RE = re.compile(r"\(\s*leader\s*\)", re.IGNORECASE)


def _norm_header(val: Any) -> str:
    txt = str(val or "").strip().lower()
    return re.sub(r"[^a-z0-9]+", "_", txt).strip("_")


def _clean_str(val: Any) -> str | None:
    if val is None:
        return None
    txt = " ".join(str(val).strip().split())
    if not txt or txt.lower() in ("-", "--", "na", "n/a", "nil", "null", "none"):
        return None
    return txt


def _read_team_rows(
    filename: str, content: bytes
) -> tuple[dict[str, str], list[tuple[int, dict[str, Any]]]]:
    lower = (filename or "").lower()
    if lower.endswith(".csv"):
        text_content = content.decode("utf-8-sig", errors="replace")
        reader = list(csv.reader(StringIO(text_content)))
        raw_rows = [(idx + 1, row) for idx, row in enumerate(reader)]
    elif lower.endswith((".xlsx", ".xlsm")):
        wb = load_workbook(BytesIO(content), data_only=True)
        ws = wb.active

        # Expand merged cells so merged Team Number cells populate all member rows
        merged_values: dict[tuple[int, int], Any] = {}
        for m_range in ws.merged_cells.ranges:
            top_val = ws.cell(row=m_range.min_row, column=m_range.min_col).value
            if top_val is not None:
                for r in range(m_range.min_row, m_range.max_row + 1):
                    for c in range(m_range.min_col, m_range.max_col + 1):
                        merged_values[(r, c)] = top_val

        raw_rows = []
        max_col = ws.max_column or 1
        for r_idx in range(1, (ws.max_row or 0) + 1):
            row_vals = []
            for c_idx in range(1, max_col + 1):
                val = merged_values.get((r_idx, c_idx))
                if val is None:
                    val = ws.cell(row=r_idx, column=c_idx).value
                row_vals.append(val)
            raw_rows.append((r_idx, row_vals))
    else:
        raise ValueError("Unsupported file format. Please upload .xlsx, .xlsm, or .csv.")

    header_idx: int | None = None
    col_map: dict[int, str] = {}
    detected_columns: dict[str, str] = {}

    for pos, (_, row_vals) in enumerate(raw_rows[:15]):
        candidate: dict[int, str] = {}
        cand_names: dict[str, str] = {}
        for c_idx, cell_val in enumerate(row_vals):
            key = TEAM_HEADER_ALIASES.get(_norm_header(cell_val))
            if key and key not in candidate.values():
                candidate[c_idx] = key
                cand_names[key] = str(cell_val).strip()
        if "team_number" in candidate.values() and "registration_number" in candidate.values():
            header_idx = pos
            col_map = candidate
            detected_columns = cand_names
            break

    if header_idx is None:
        raise ValueError(
            "Could not detect required 'Team Number' and 'Registration Number' columns."
        )

    parsed: list[tuple[int, dict[str, Any]]] = []
    last_team_number: str | None = None
    for row_num, row_vals in raw_rows[header_idx + 1 :]:
        if not any(v is not None and str(v).strip() != "" for v in row_vals):
            continue
        item: dict[str, Any] = {}
        for c_idx, field_name in col_map.items():
            if c_idx < len(row_vals):
                item[field_name] = row_vals[c_idx]
        t_val = _clean_str(item.get("team_number"))
        if t_val:
            last_team_number = t_val.upper()
        elif last_team_number:
            item["team_number"] = last_team_number
        parsed.append((row_num, item))

    return detected_columns, parsed


def process_complete_team_import(
    db: Session,
    *,
    filename: str,
    content: bytes,
    dry_run: bool = True,
    admin: Admin | None = None,
) -> TeamImportResponse:
    detected_columns, rows = _read_team_rows(filename, content)

    errors: list[TeamImportErrorRow] = []
    duplicate_count = 0
    conflict_count = 0
    skipped_count = 0

    # Group rows by Team Number while preserving order and detecting non-contiguous duplicates
    teams_grouped: dict[str, list[tuple[int, dict[str, Any]]]] = {}
    closed_team_numbers: set[str] = set()
    prev_team_num: str | None = None

    for row_num, raw in rows:
        t_num_raw = _clean_str(raw.get("team_number"))
        if not t_num_raw:
            errors.append(
                TeamImportErrorRow(
                    row_number=row_num,
                    error_type="VALIDATION",
                    reason="Missing Team Number.",
                )
            )
            continue
        t_num = t_num_raw.upper()
        if t_num != prev_team_num:
            if prev_team_num is not None:
                closed_team_numbers.add(prev_team_num)
            if t_num in closed_team_numbers:
                duplicate_count += 1
                errors.append(
                    TeamImportErrorRow(
                        row_number=row_num,
                        team_number=t_num,
                        error_type="DUPLICATE",
                        reason=f"Duplicate Team Number block '{t_num}' appears multiple times in file.",
                    )
                )
                continue
            prev_team_num = t_num
        teams_grouped.setdefault(t_num, []).append((row_num, raw))

    # Preload DB state for fast conflict & master student matching
    all_reg_nos: set[str] = set()
    for t_rows in teams_grouped.values():
        for _, raw in t_rows:
            reg_raw = _clean_str(raw.get("registration_number"))
            if reg_raw:
                all_reg_nos.add(normalize_reg_no(reg_raw))

    students_by_reg: dict[str, Student] = {}
    if all_reg_nos:
        for st in db.query(Student).filter(Student.registration_number.in_(list(all_reg_nos))).all():
            students_by_reg[st.registration_number] = st

    existing_team_numbers: set[str] = {
        row[0].upper()
        for row in db.execute(select(Team.team_number)).all()
    }
    existing_member_regs: set[str] = {
        row[0].upper()
        for row in db.execute(select(TeamMember.registration_number)).all()
    }

    faculties_by_code: dict[str, Faculty] = {}
    faculties_by_name: dict[str, Faculty] = {}
    for fac in db.query(Faculty).all():
        faculties_by_code[fac.faculty_code.strip().upper()] = fac
        faculties_by_name[normalize_name(fac.name).lower()] = fac

    seen_reg_in_file: dict[str, str] = {}
    valid_teams: list[dict[str, Any]] = []
    preview_teams: list[TeamImportPreviewItem] = []

    for t_num, t_rows in teams_grouped.items():
        if t_num in existing_team_numbers:
            conflict_count += 1
            skipped_count += 1
            errors.append(
                TeamImportErrorRow(
                    row_number=t_rows[0][0],
                    team_number=t_num,
                    error_type="CONFLICT",
                    reason=f"Team '{t_num}' already exists in PostgreSQL (preserved without overwriting).",
                )
            )
            continue

        if not (2 <= len(t_rows) <= 4):
            errors.append(
                TeamImportErrorRow(
                    row_number=t_rows[0][0],
                    team_number=t_num,
                    error_type="VALIDATION",
                    reason=f"Team '{t_num}' has {len(t_rows)} member(s); expected 2 to 4 members.",
                )
            )
            continue

        team_ok = True
        parsed_members: list[dict[str, Any]] = []
        faculty_match: Faculty | None = None

        for idx, (row_num, raw) in enumerate(t_rows, start=1):
            reg_raw = _clean_str(raw.get("registration_number"))
            if not reg_raw:
                team_ok = False
                errors.append(
                    TeamImportErrorRow(
                        row_number=row_num,
                        team_number=t_num,
                        error_type="VALIDATION",
                        reason="Missing Registration Number.",
                    )
                )
                continue
            reg = normalize_reg_no(reg_raw)
            if not REG_NO_REGEX.match(reg):
                team_ok = False
                errors.append(
                    TeamImportErrorRow(
                        row_number=row_num,
                        team_number=t_num,
                        registration_number=reg,
                        error_type="VALIDATION",
                        reason="Invalid Registration Number format.",
                    )
                )
                continue

            if reg in seen_reg_in_file:
                team_ok = False
                duplicate_count += 1
                errors.append(
                    TeamImportErrorRow(
                        row_number=row_num,
                        team_number=t_num,
                        registration_number=reg,
                        error_type="DUPLICATE",
                        reason=f"Student {reg} appears in multiple teams ({seen_reg_in_file[reg]} and {t_num}).",
                    )
                )
                continue

            if reg in existing_member_regs:
                team_ok = False
                conflict_count += 1
                errors.append(
                    TeamImportErrorRow(
                        row_number=row_num,
                        team_number=t_num,
                        registration_number=reg,
                        error_type="CONFLICT",
                        reason=f"Student {reg} is already registered in an existing database team.",
                    )
                )
                continue

            db_student = students_by_reg.get(reg)
            if db_student is None:
                team_ok = False
                errors.append(
                    TeamImportErrorRow(
                        row_number=row_num,
                        team_number=t_num,
                        registration_number=reg,
                        student_name=_clean_str(raw.get("student_name")),
                        error_type="MISSING_STUDENT",
                        reason=f"Student {reg} not found in III-II / master students table. Import student master data first.",
                    )
                )
                continue

            raw_name = _clean_str(raw.get("student_name")) or db_student.name
            is_leader = bool(LEADER_TAG_RE.search(raw_name))
            clean_name = normalize_name(LEADER_TAG_RE.sub("", raw_name)) or db_student.name

            gender_raw = _clean_str(raw.get("gender")) or db_student.gender or ""
            gender = (
                "Male"
                if gender_raw.lower() in ("m", "male")
                else "Female"
                if gender_raw.lower() in ("f", "female")
                else None
            )
            if gender is None:
                team_ok = False
                errors.append(
                    TeamImportErrorRow(
                        row_number=row_num,
                        team_number=t_num,
                        registration_number=reg,
                        student_name=clean_name,
                        error_type="VALIDATION",
                        reason="Missing or invalid gender (expected Male/Female).",
                    )
                )
                continue

            sec_raw = (_clean_str(raw.get("section")) or db_student.section or "").upper()
            if not SECTION_REGEX.match(sec_raw):
                team_ok = False
                errors.append(
                    TeamImportErrorRow(
                        row_number=row_num,
                        team_number=t_num,
                        registration_number=reg,
                        student_name=clean_name,
                        error_type="VALIDATION",
                        reason=f"Invalid or missing section '{sec_raw}'.",
                    )
                )
                continue

            mobile = normalize_mobile(_clean_str(raw.get("mobile_number")) or db_student.mobile_number or "")
            if not MOBILE_REGEX.match(mobile):
                team_ok = False
                errors.append(
                    TeamImportErrorRow(
                        row_number=row_num,
                        team_number=t_num,
                        registration_number=reg,
                        student_name=clean_name,
                        error_type="VALIDATION",
                        reason="Missing or invalid 10-digit mobile number.",
                    )
                )
                continue

            email = normalize_email(_clean_str(raw.get("email")) or db_student.email or "")
            if not is_valid_email(email):
                team_ok = False
                errors.append(
                    TeamImportErrorRow(
                        row_number=row_num,
                        team_number=t_num,
                        registration_number=reg,
                        student_name=clean_name,
                        error_type="VALIDATION",
                        reason="Missing or invalid email address.",
                    )
                )
                continue

            github_url = normalize_github_url(_clean_str(raw.get("github_url")) or "")
            linkedin_url = normalize_linkedin_url(_clean_str(raw.get("linkedin_url")) or "")
            if not github_url or not linkedin_url:
                team_ok = False
                errors.append(
                    TeamImportErrorRow(
                        row_number=row_num,
                        team_number=t_num,
                        registration_number=reg,
                        student_name=clean_name,
                        error_type="VALIDATION",
                        reason="Missing GitHub or LinkedIn URL.",
                    )
                )
                continue

            cgpa: Decimal | None = db_student.cgpa
            cgpa_raw = _clean_str(raw.get("cgpa"))
            if cgpa_raw is not None:
                try:
                    cgpa = validate_cgpa_value(cgpa_raw)
                except Exception:
                    pass

            if faculty_match is None:
                f_code = _clean_str(raw.get("faculty_code"))
                f_name = _clean_str(raw.get("faculty"))
                if f_code and f_code.upper() in faculties_by_code:
                    faculty_match = faculties_by_code[f_code.upper()]
                elif f_name and normalize_name(f_name).lower() in faculties_by_name:
                    faculty_match = faculties_by_name[normalize_name(f_name).lower()]

            seen_reg_in_file[reg] = t_num
            parsed_members.append(
                {
                    "student": db_student,
                    "is_leader": is_leader,
                    "member_order": idx,
                    "student_name": clean_name,
                    "registration_number": reg,
                    "gender": gender,
                    "mobile_number": mobile,
                    "email": email,
                    "cgpa": cgpa,
                    "section": sec_raw,
                    "group_name": get_group_for_section(sec_raw),
                    "github_url": github_url,
                    "linkedin_url": linkedin_url,
                }
            )

        if not team_ok or len(parsed_members) != len(t_rows):
            continue

        if not any(m["is_leader"] for m in parsed_members):
            parsed_members[0]["is_leader"] = True

        leader_m = next(m for m in parsed_members if m["is_leader"])
        team_group = leader_m["group_name"]

        valid_teams.append(
            {
                "team_number": t_num,
                "group_name": team_group,
                "team_size": len(parsed_members),
                "leader": leader_m,
                "members": parsed_members,
                "faculty": faculty_match,
            }
        )
        preview_teams.append(
            TeamImportPreviewItem(
                team_number=t_num,
                group_name=team_group,
                team_size=len(parsed_members),
                leader_registration_number=leader_m["registration_number"],
                leader_name=leader_m["student_name"],
                member_registrations=[m["registration_number"] for m in parsed_members],
                faculty_name=faculty_match.name if faculty_match else None,
            )
        )

    imported_teams_count = 0
    imported_members_count = 0

    if not dry_run and valid_teams:
        try:
            max_seq = 0
            for vt in valid_teams:
                team_obj = Team(
                    team_number=vt["team_number"],
                    group_name=vt["group_name"],
                    team_size=vt["team_size"],
                    leader_student_id=vt["leader"]["student"].id,
                    is_locked=True,
                )
                db.add(team_obj)
                db.flush()

                for m in vt["members"]:
                    db_st: Student = m["student"]
                    if not db_st.mobile_number:
                        db_st.mobile_number = m["mobile_number"]
                    if not db_st.email:
                        db_st.email = m["email"]
                    if not db_st.gender:
                        db_st.gender = m["gender"]
                    if not db_st.section:
                        db_st.section = m["section"]
                    if db_st.cgpa is None and m["cgpa"] is not None:
                        db_st.cgpa = m["cgpa"]

                    db.add(
                        TeamMember(
                            team_id=team_obj.id,
                            student_id=db_st.id,
                            is_leader=m["is_leader"],
                            member_order=m["member_order"],
                            student_name=m["student_name"],
                            registration_number=m["registration_number"],
                            gender=m["gender"],
                            mobile_number=m["mobile_number"],
                            email=m["email"],
                            cgpa=m["cgpa"],
                            section=m["section"],
                            group_name=m["group_name"],
                            github_url=m["github_url"],
                            linkedin_url=m["linkedin_url"],
                        )
                    )
                    imported_members_count += 1

                db.add(
                    TermsAcceptance(
                        team_id=team_obj.id,
                        leader_student_id=vt["leader"]["student"].id,
                        accepted=True,
                        confirmation_text=build_terms_confirmation_text(vt["team_size"]),
                    )
                )

                if vt["faculty"] is not None:
                    fac_obj: Faculty = vt["faculty"]
                    db.add(
                        FacultyTeamAllocation(
                            faculty_id=fac_obj.id,
                            team_id=team_obj.id,
                            allocated_by=admin.username if admin else "import",
                        )
                    )
                    db.add(
                        AllocationHistory(
                            team_id=team_obj.id,
                            team_number=vt["team_number"],
                            previous_faculty_id=None,
                            new_faculty_id=fac_obj.id,
                            action="ALLOCATE",
                            reason="Imported from complete team Excel",
                            changed_by=admin.username if admin else "import",
                        )
                    )

                if vt["team_number"].startswith(TEAM_BATCH_PREFIX):
                    suffix = vt["team_number"][len(TEAM_BATCH_PREFIX) :]
                    if suffix.isdigit():
                        max_seq = max(max_seq, int(suffix))

                imported_teams_count += 1

            # Sync 24CSE team counter so future student registrations continue cleanly
            if max_seq > 0:
                counter = (
                    db.query(TeamCounter)
                    .filter(TeamCounter.group_name == TEAM_BATCH_COUNTER_KEY)
                    .first()
                )
                if counter is None:
                    db.add(
                        TeamCounter(
                            group_name=TEAM_BATCH_COUNTER_KEY,
                            prefix=TEAM_BATCH_PREFIX,
                            last_number=max_seq,
                        )
                    )
                elif counter.last_number < max_seq:
                    counter.last_number = max_seq

            db.add(
                StudentImportLog(
                    admin_id=admin.id if admin else None,
                    admin_username=admin.username if admin else "system",
                    filename=f"TEAM_IMPORT: {filename}"[:255],
                    source_type="UPLOAD",
                    status="SUCCESS" if not errors else "PARTIAL",
                    total_rows=len(rows),
                    inserted_count=imported_teams_count,
                    updated_count=0,
                    unchanged_count=skipped_count,
                    invalid_count=len(errors),
                    duplicate_count=duplicate_count,
                    manual_verification_count=conflict_count,
                )
            )
            db.commit()
            cache_delete("admin:stats:v2", "faculty:dashboard:v1", "faculty:guide_roster:v1")
        except Exception:
            db.rollback()
            raise

    return TeamImportResponse(
        filename=filename,
        dry_run=dry_run,
        detected_columns=detected_columns,
        total_rows=len(rows),
        total_teams_detected=len(teams_grouped),
        valid_teams_count=len(valid_teams),
        imported_teams_count=imported_teams_count,
        imported_members_count=imported_members_count,
        skipped_count=skipped_count,
        failed_count=len(errors),
        duplicate_count=duplicate_count,
        conflict_count=conflict_count,
        preview_teams=preview_teams,
        errors=errors,
    )
