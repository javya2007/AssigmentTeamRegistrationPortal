"""Three-file Excel integration & validation script for Railway PostgreSQL.

Processes:
  1. III-II_Student_Nominal_Rolls_with_CGPA.xlsx (authoritative student master)
  2. III-II Student Nominal Rolls.xlsx (reference & cross-validation only; no duplicates)
  3. Complete_Team_Details.xlsx (teams & team_members, with carry-forward team numbers)

Usage:
  Dry-run validation report (default):
    .\.venv\Scripts\python.exe scripts\import_three_excel_files.py

  Commit validated students & teams to PostgreSQL:
    .\.venv\Scripts\python.exe scripts\import_three_excel_files.py --commit
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from openpyxl import load_workbook

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database import SessionLocal
from app.models import Student
from app.security import hash_secret
from app.services.team_import_service import process_complete_team_import
from app.services.validation import (
    REG_NO_REGEX,
    format_dob_ddmmyyyy,
    normalize_name,
    normalize_reg_no,
    parse_flexible_dob,
    resolve_student_group_code,
    validate_cgpa_value,
)

DATA_DIR = BACKEND_DIR / "data"


def _pick_existing(candidates: list[Path]) -> Path | None:
    for p in candidates:
        if p.is_file():
            return p
    return None


def _read_nominal_reference(path: Path) -> dict[str, dict]:
    wb = load_workbook(path, data_only=True)
    ws = wb.active
    header_row = None
    col_map: dict[str, int] = {}

    for r_idx, row in enumerate(ws.iter_rows(min_row=1, max_row=15, values_only=True), start=1):
        norm = [str(c or "").strip().lower() for c in row]
        if any(h in ("reg.no", "reg no", "registration_number", "htno", "hall ticket number") for h in norm):
            header_row = r_idx
            for c_idx, h in enumerate(norm):
                if h in ("reg.no", "reg no", "registration_number", "htno", "hall ticket number"):
                    col_map["reg"] = c_idx
                elif h in ("name", "student name", "student_name"):
                    col_map["name"] = c_idx
                elif h == "gender":
                    col_map["gender"] = c_idx
                elif h in ("dob", "date of birth", "date_of_birth"):
                    col_map["dob"] = c_idx
                elif h in ("section", "sec"):
                    col_map["section"] = c_idx
                elif h == "cgpa":
                    col_map["cgpa"] = c_idx
            break

    if header_row is None or "reg" not in col_map:
        raise ValueError(f"Could not detect registration column in {path.name}.")

    records: dict[str, dict] = {}
    for row in ws.iter_rows(min_row=header_row + 1, values_only=True):
        if not any(v is not None and str(v).strip() != "" for v in row):
            continue
        raw_reg = row[col_map["reg"]] if col_map["reg"] < len(row) else None
        if raw_reg is None or str(raw_reg).strip() == "":
            continue
        reg = normalize_reg_no(str(raw_reg))
        if not REG_NO_REGEX.match(reg) or reg in records:
            continue

        raw_dob = row[col_map["dob"]] if "dob" in col_map and col_map["dob"] < len(row) else None
        parsed_dob = (
            parse_flexible_dob(raw_dob)
            if raw_dob is not None and str(raw_dob).strip() != ""
            else None
        )
        raw_cgpa = row[col_map["cgpa"]] if "cgpa" in col_map and col_map["cgpa"] < len(row) else None
        cgpa_val = (
            validate_cgpa_value(raw_cgpa)
            if raw_cgpa is not None and str(raw_cgpa).strip() != ""
            else None
        )
        raw_sec = row[col_map["section"]] if "section" in col_map and col_map["section"] < len(row) else None
        raw_gender = row[col_map["gender"]] if "gender" in col_map and col_map["gender"] < len(row) else None
        raw_name = row[col_map["name"]] if "name" in col_map and col_map["name"] < len(row) else ""

        records[reg] = {
            "registration_number": reg,
            "name": normalize_name(str(raw_name or "")),
            "gender": str(raw_gender).strip().title() if raw_gender and str(raw_gender).strip() else None,
            "date_of_birth": parsed_dob,
            "section": str(raw_sec).strip().upper() if raw_sec and str(raw_sec).strip() else None,
            "cgpa": cgpa_val,
        }
    return records


def main() -> None:
    parser = argparse.ArgumentParser(description="Integrate 3 Excel files into PostgreSQL.")
    parser.add_argument("--commit", action="store_true", help="Commit changes to PostgreSQL.")
    args = parser.parse_args()

    cgpa_file = _pick_existing([
        DATA_DIR / "III-II_Student_Nominal_Rolls_with_CGPA.xlsx",
        DATA_DIR / "III-II_Student_Nominal_Rolls_with_CGPA (1).xlsx",
    ])
    ref_file = _pick_existing([
        DATA_DIR / "III-II Student Nominal Rolls.xlsx",
        DATA_DIR / "III-II_Student_Nominal_Rolls.xlsx",
    ])
    teams_file = _pick_existing([
        DATA_DIR / "Complete_Team_Details.xlsx",
    ])

    if not cgpa_file:
        raise FileNotFoundError("Missing III-II_Student_Nominal_Rolls_with_CGPA.xlsx in backend/data/.")
    if not teams_file:
        raise FileNotFoundError("Missing Complete_Team_Details.xlsx in backend/data/.")

    cgpa_students = _read_nominal_reference(cgpa_file)
    print(f"File 1 ({cgpa_file.name}): {len(cgpa_students)} unique validated students")

    if ref_file:
        ref_students = _read_nominal_reference(ref_file)
        only_in_ref = sorted(set(ref_students.keys()) - set(cgpa_students.keys()))
        dob_mismatches = [
            reg
            for reg in (set(ref_students.keys()) & set(cgpa_students.keys()))
            if ref_students[reg]["date_of_birth"]
            and cgpa_students[reg]["date_of_birth"]
            and ref_students[reg]["date_of_birth"] != cgpa_students[reg]["date_of_birth"]
        ]
        print(
            f"File 2 ({ref_file.name}): {len(ref_students)} reference rows "
            f"(only_in_ref={len(only_in_ref)}, dob_mismatches={len(dob_mismatches)})"
        )
    else:
        print("File 2 (III-II Student Nominal Rolls.xlsx): not found in backend/data/ (skipped reference check)")

    with SessionLocal() as db:
        existing_regs = {s.registration_number for s in db.query(Student).all()}
        missing_regs = sorted(set(cgpa_students.keys()) - existing_regs)
        print(f"PostgreSQL students: {len(existing_regs)} existing, {len(missing_regs)} new to insert")

        if args.commit and missing_regs:
            for reg in missing_regs:
                rec = cgpa_students[reg]
                if rec["date_of_birth"] is None:
                    continue
                db.add(
                    Student(
                        registration_number=reg,
                        name=rec["name"],
                        date_of_birth=rec["date_of_birth"],
                        password_hash=hash_secret(format_dob_ddmmyyyy(rec["date_of_birth"])),
                        is_password_set=False,
                        gender=rec["gender"],
                        cgpa=rec["cgpa"],
                        branch="CSE",
                        year="III Year",
                        academic_year="2026-27",
                        semester="III-II",
                        section=rec["section"],
                        group_name=resolve_student_group_code(None, rec["section"]),
                    )
                )
            db.commit()
            print(f"Inserted {len(missing_regs)} new student(s) into PostgreSQL.")

        team_bytes = teams_file.read_bytes()
        team_res = process_complete_team_import(
            db,
            filename=teams_file.name,
            content=team_bytes,
            dry_run=not args.commit,
            admin=None,
        )
        print(
            f"File 3 ({teams_file.name}): detected={team_res.total_teams_detected} teams, "
            f"valid={team_res.valid_teams_count}, imported={team_res.imported_teams_count}, "
            f"skipped/conflicts={team_res.skipped_count}, errors={team_res.failed_count}"
        )

    if not args.commit:
        print("\n[DRY RUN] No database changes committed. Re-run with --commit to apply.")


if __name__ == "__main__":
    main()
