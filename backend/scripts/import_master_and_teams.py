"""Safe, idempotent import & verification script for Student Master Data and Registered Teams.

Features:
  - Dry-run mode by default (no DB writes unless --commit is explicitly passed).
  - Never drops, truncates, or overwrites existing students or teams.
  - Preserves leading zeros in registration numbers (trimmed uppercase strings).
  - Does not guess academic year/semester unless present in source file or passed via --year/--semester.
  - Outputs full Phase 5 & Phase 6 Student, Team, and Database Integrity reports.

Usage:
  1. Dry-run preview (default):
     .\.venv\Scripts\python.exe scripts\import_master_and_teams.py --student-file "data\III-II_Student_Nominal_Rolls_with_CGPA (1).xlsx" --team-file "data\Complete_Team_Details.xlsx"

  2. Commit to database (only after reviewing dry-run report):
     .\.venv\Scripts\python.exe scripts\import_master_and_teams.py --student-file "data\III-II_Student_Nominal_Rolls_with_CGPA (1).xlsx" --team-file "data\Complete_Team_Details.xlsx" --commit
"""

from __future__ import annotations

import argparse
from decimal import Decimal
import json
from pathlib import Path
import re
import sys
from typing import Any

from openpyxl import load_workbook
from sqlalchemy import func, text

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database import SessionLocal
from app.models import Student, Team, TeamMember
from app.security import hash_secret
from app.services.team_import_service import process_complete_team_import
from app.services.validation import (
    MOBILE_REGEX,
    REG_NO_REGEX,
    SECTION_REGEX,
    format_dob_ddmmyyyy,
    is_valid_email,
    is_valid_student_name,
    normalize_email,
    normalize_mobile,
    normalize_name,
    normalize_reg_no,
    parse_flexible_dob,
    resolve_student_group_code,
    validate_cgpa_value,
)

HEADER_ALIASES = {
    "registration_number": "registration_number",
    "reg_no": "registration_number",
    "regno": "registration_number",
    "regd_no": "registration_number",
    "htno": "registration_number",
    "hall_ticket_no": "registration_number",
    "name": "name",
    "student_name": "name",
    "full_name": "name",
    "gender": "gender",
    "dob": "date_of_birth",
    "date_of_birth": "date_of_birth",
    "section": "section",
    "sec": "section",
    "cgpa": "cgpa",
    "mobile": "mobile_number",
    "mobile_number": "mobile_number",
    "email": "email",
    "email_id": "email",
    "year": "year",
    "academic_year": "academic_year",
    "semester": "semester",
    "sem": "semester",
    "branch": "branch",
}


def _norm_header(val: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(val or "").strip().lower()).strip("_")


def _clean_str(val: Any) -> str | None:
    if val is None:
        return None
    s = " ".join(str(val).strip().split())
    if not s or s.lower() in ("-", "--", "na", "n/a", "nil", "null", "none"):
        return None
    return s


def _parse_student_workbook(path: Path) -> tuple[int, list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    wb = load_workbook(path, data_only=True)
    ws = wb.active

    header_row = None
    col_map: dict[int, str] = {}
    for r_idx, row in enumerate(ws.iter_rows(min_row=1, max_row=15, values_only=True), start=1):
        cand: dict[int, str] = {}
        for c_idx, cell_val in enumerate(row):
            key = HEADER_ALIASES.get(_norm_header(cell_val))
            if key and key not in cand.values():
                cand[c_idx] = key
        if "registration_number" in cand.values():
            header_row = r_idx
            col_map = cand
            break

    if header_row is None:
        raise ValueError(f"Could not detect registration number header in {path}")

    total_rows = 0
    valid_records: list[dict[str, Any]] = []
    invalid_records: list[dict[str, Any]] = []
    duplicate_regs: list[str] = []
    seen_regs: set[str] = set()

    for r_idx, row in enumerate(ws.iter_rows(min_row=header_row + 1, values_only=True), start=header_row + 1):
        if not any(v is not None and str(v).strip() != "" for v in row):
            continue
        raw: dict[str, Any] = {
            field: (row[c_idx] if c_idx < len(row) else None)
            for c_idx, field in col_map.items()
        }
        reg_raw = _clean_str(raw.get("registration_number"))
        if not reg_raw:
            total_rows += 1
            invalid_records.append({"row": r_idx, "reason": "Missing registration number"})
            continue
        total_rows += 1
        reg = normalize_reg_no(reg_raw)
        if not REG_NO_REGEX.match(reg):
            invalid_records.append({"row": r_idx, "registration_number": reg, "reason": "Invalid registration number format"})
            continue
        if reg in seen_regs:
            duplicate_regs.append(reg)
            continue
        seen_regs.add(reg)

        name_raw = _clean_str(raw.get("name"))
        if not name_raw or not is_valid_student_name(normalize_name(name_raw)):
            invalid_records.append({"row": r_idx, "registration_number": reg, "reason": "Missing or invalid student name"})
            continue

        dob_raw = raw.get("date_of_birth")
        if dob_raw is None or str(dob_raw).strip() == "":
            invalid_records.append({"row": r_idx, "registration_number": reg, "reason": "Missing Date of Birth"})
            continue
        try:
            parsed_dob = parse_flexible_dob(dob_raw)
        except Exception as exc:
            invalid_records.append({"row": r_idx, "registration_number": reg, "reason": f"Invalid DOB: {exc}"})
            continue

        sec_raw = _clean_str(raw.get("section"))
        section = sec_raw.upper() if sec_raw else None
        if section and not SECTION_REGEX.match(section):
            invalid_records.append({"row": r_idx, "registration_number": reg, "reason": f"Invalid section '{section}'"})
            continue

        g_raw = (_clean_str(raw.get("gender")) or "").lower()
        gender = "Male" if g_raw in ("m", "male") else "Female" if g_raw in ("f", "female") else None

        cgpa: Decimal | None = None
        cgpa_raw = _clean_str(raw.get("cgpa"))
        if cgpa_raw is not None:
            try:
                cgpa = validate_cgpa_value(cgpa_raw)
            except Exception:
                cgpa = None

        mob_raw = _clean_str(raw.get("mobile_number"))
        mobile = normalize_mobile(mob_raw) if mob_raw else None
        if mobile and not MOBILE_REGEX.match(mobile):
            mobile = None

        email_raw = _clean_str(raw.get("email"))
        email = normalize_email(email_raw) if email_raw else None
        if email and not is_valid_email(email):
            email = None

        valid_records.append(
            {
                "registration_number": reg,
                "name": normalize_name(name_raw),
                "date_of_birth": parsed_dob,
                "gender": gender,
                "section": section,
                "group_name": resolve_student_group_code(None, section) if section else None,
                "cgpa": cgpa,
                "mobile_number": mobile,
                "email": email,
                "year": _clean_str(raw.get("year")),
                "academic_year": _clean_str(raw.get("academic_year")),
                "semester": _clean_str(raw.get("semester")),
                "branch": _clean_str(raw.get("branch")),
            }
        )

    return total_rows, valid_records, invalid_records, duplicate_regs


def _run_verification_queries(db) -> dict[str, Any]:
    students_count = db.query(func.count(Student.id)).scalar() or 0
    teams_count = db.query(func.count(Team.id)).scalar() or 0
    members_count = db.query(func.count(TeamMember.id)).scalar() or 0
    second_year_count = (
        db.query(func.count(Student.id))
        .filter((Student.year == "II Year") | (Student.semester == "II-II"))
        .scalar()
        or 0
    )
    third_year_count = (
        db.query(func.count(Student.id))
        .filter((Student.year == "III Year") | (Student.semester == "III-II"))
        .scalar()
        or 0
    )
    missing_dob_or_section = (
        db.query(func.count(Student.id))
        .filter((Student.date_of_birth.is_(None)) | (Student.section.is_(None)))
        .scalar()
        or 0
    )
    bad_team_sizes = db.execute(
        text(
            "SELECT t.team_number, COUNT(tm.id) "
            "FROM teams t LEFT JOIN team_members tm ON tm.team_id = t.id "
            "GROUP BY t.id, t.team_number, t.team_size "
            "HAVING COUNT(tm.id) <> t.team_size OR COUNT(tm.id) < 2 OR COUNT(tm.id) > 4"
        )
    ).all()
    orphan_members = db.execute(
        text(
            "SELECT COUNT(*) FROM team_members tm "
            "LEFT JOIN students s ON s.id = tm.student_id "
            "WHERE s.id IS NULL"
        )
    ).scalar() or 0
    dup_regs = db.execute(
        text(
            "SELECT registration_number, COUNT(*) FROM students "
            "GROUP BY registration_number HAVING COUNT(*) > 1"
        )
    ).all()
    dup_team_members = db.execute(
        text(
            "SELECT student_id, COUNT(*) FROM team_members "
            "GROUP BY student_id HAVING COUNT(*) > 1"
        )
    ).all()

    return {
        "students_count": int(students_count),
        "teams_count": int(teams_count),
        "team_members_count": int(members_count),
        "second_year_count": int(second_year_count),
        "third_year_count": int(third_year_count),
        "missing_dob_or_section": int(missing_dob_or_section),
        "teams_with_incorrect_member_counts": [list(r) for r in bad_team_sizes],
        "orphan_team_members": int(orphan_members),
        "duplicate_student_registrations": [list(r) for r in dup_regs],
        "duplicate_team_memberships": [list(r) for r in dup_team_members],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Import student master & registered teams safely.")
    parser.add_argument("--student-file", action="append", default=[], help="Path to student master Excel file (repeatable).")
    parser.add_argument("--team-file", default=None, help="Path to registered teams Excel file.")
    parser.add_argument("--year", default=None, help="Optional verified year label if absent in student file (e.g. 'II Year' or 'III Year').")
    parser.add_argument("--semester", default=None, help="Optional verified semester label if absent in student file (e.g. 'II-II' or 'III-II').")
    parser.add_argument("--commit", action="store_true", help="Commit changes to PostgreSQL.")
    parser.add_argument("--report-out", default=None, help="Optional JSON path for full import report.")
    args = parser.parse_args()

    report: dict[str, Any] = {"dry_run": not args.commit, "students": [], "teams": None, "verification": None}

    with SessionLocal() as db:
        for sf in args.student_file:
            path = Path(sf)
            if not path.is_absolute():
                path = BACKEND_DIR / sf
            total_rows, valid_recs, invalid_recs, dup_regs = _parse_student_workbook(path)
            existing_map = {
                s.registration_number: s
                for s in db.query(Student)
                .filter(Student.registration_number.in_([r["registration_number"] for r in valid_recs]))
                .all()
            } if valid_recs else {}

            inserted = 0
            updated = 0
            already_existing = 0
            conflicts: list[dict[str, Any]] = []

            for rec in valid_recs:
                reg = rec["registration_number"]
                st = existing_map.get(reg)
                resolved_year = rec["year"] or args.year
                resolved_sem = rec["semester"] or args.semester
                if st is None:
                    inserted += 1
                    if args.commit:
                        db.add(
                            Student(
                                registration_number=reg,
                                name=rec["name"],
                                date_of_birth=rec["date_of_birth"],
                                password_hash=hash_secret(format_dob_ddmmyyyy(rec["date_of_birth"])),
                                is_password_set=False,
                                gender=rec["gender"],
                                mobile_number=rec["mobile_number"],
                                email=rec["email"],
                                cgpa=rec["cgpa"],
                                branch=rec["branch"] or "CSE",
                                year=resolved_year,
                                academic_year=rec["academic_year"],
                                semester=resolved_sem,
                                section=rec["section"],
                                group_name=rec["group_name"],
                            )
                        )
                else:
                    changed = False
                    if not st.gender and rec["gender"]:
                        if args.commit:
                            st.gender = rec["gender"]
                        changed = True
                    if not st.section and rec["section"]:
                        if args.commit:
                            st.section = rec["section"]
                            st.group_name = rec["group_name"]
                        changed = True
                    if st.cgpa is None and rec["cgpa"] is not None:
                        if args.commit:
                            st.cgpa = rec["cgpa"]
                        changed = True
                    if not st.mobile_number and rec["mobile_number"]:
                        if args.commit:
                            st.mobile_number = rec["mobile_number"]
                        changed = True
                    if not st.email and rec["email"]:
                        if args.commit:
                            st.email = rec["email"]
                        changed = True
                    if not st.year and resolved_year:
                        if args.commit:
                            st.year = resolved_year
                        changed = True
                    if not st.semester and resolved_sem:
                        if args.commit:
                            st.semester = resolved_sem
                        changed = True
                    if st.date_of_birth != rec["date_of_birth"]:
                        conflicts.append({"registration_number": reg, "field": "date_of_birth", "db": str(st.date_of_birth), "excel": str(rec["date_of_birth"])})
                    if changed:
                        updated += 1
                    else:
                        already_existing += 1

            if args.commit:
                db.commit()

            report["students"].append(
                {
                    "file": path.name,
                    "total_source_records": total_rows,
                    "inserted_records": inserted,
                    "updated_records": updated,
                    "already_existing_records": already_existing,
                    "invalid_records_count": len(invalid_recs),
                    "duplicate_registration_numbers_count": len(dup_regs),
                    "conflicts_count": len(conflicts),
                    "invalid_records": invalid_recs[:50],
                    "duplicate_registration_numbers": dup_regs[:50],
                    "conflicts": conflicts[:50],
                }
            )

        if args.team_file:
            t_path = Path(args.team_file)
            if not t_path.is_absolute():
                t_path = BACKEND_DIR / args.team_file
            team_res = process_complete_team_import(
                db,
                filename=t_path.name,
                content=t_path.read_bytes(),
                dry_run=not args.commit,
                admin=None,
            )
            report["teams"] = team_res.model_dump()

        report["verification"] = _run_verification_queries(db)

    output_json = json.dumps(report, indent=2, default=str)
    print(output_json)
    if args.report_out:
        Path(args.report_out).write_text(output_json, encoding="utf-8")


if __name__ == "__main__":
    main()
