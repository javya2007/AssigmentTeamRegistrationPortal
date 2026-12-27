"""Safely import missing 24-series students into PostgreSQL without touching 25-series records.

Sources (in backend/data/):
  1. III-II_Student_Nominal_Rolls_with_CGPA (1).xlsx / III-II_Student_Nominal_Rolls_with_CGPA.xlsx
  2. Complete_Team_Details.xlsx (optional enrichment for mobile_number / email on new 24-series rows)

Usage:
  Dry-run report (default, no DB changes):
    .\.venv\Scripts\python.exe scripts\import_24_series_students.py

  Commit transaction & run SQL verification counts:
    .\.venv\Scripts\python.exe scripts\import_24_series_students.py --commit
"""

from __future__ import annotations

import argparse
from decimal import Decimal
from pathlib import Path
import sys

from openpyxl import load_workbook
from sqlalchemy import text

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database import SessionLocal
from app.models import Student
from app.security import hash_secret
from app.services.validation import (
    MOBILE_REGEX,
    REG_NO_REGEX,
    SECTION_REGEX,
    format_dob_ddmmyyyy,
    is_valid_email,
    normalize_email,
    normalize_mobile,
    normalize_name,
    normalize_reg_no,
    parse_flexible_dob,
    resolve_student_group_code,
    validate_cgpa_value,
)

DATA_DIR = BACKEND_DIR / "data"


def _find_master_excel() -> Path:
    for name in (
        "III-II_Student_Nominal_Rolls_with_CGPA (1).xlsx",
        "III-II_Student_Nominal_Rolls_with_CGPA.xlsx",
    ):
        p = DATA_DIR / name
        if p.is_file():
            return p
    raise FileNotFoundError("Could not find III-II_Student_Nominal_Rolls_with_CGPA.xlsx in backend/data/.")


def _load_team_contact_enrichment() -> dict[str, dict[str, str | None]]:
    team_path = DATA_DIR / "Complete_Team_Details.xlsx"
    if not team_path.is_file():
        return {}
    wb = load_workbook(team_path, data_only=True)
    ws = wb.active
    contacts: dict[str, dict[str, str | None]] = {}
    header_row = None
    col_map: dict[str, int] = {}
    for r_idx, row in enumerate(ws.iter_rows(min_row=1, max_row=10, values_only=True), start=1):
        norm = [str(c or "").strip().lower() for c in row]
        if "registration number" in norm:
            header_row = r_idx
            for c_idx, h in enumerate(norm):
                if h in ("registration number", "reg.no", "htno"):
                    col_map["reg"] = c_idx
                elif h in ("mobile number", "mobile"):
                    col_map["mobile"] = c_idx
                elif h in ("email id", "email"):
                    col_map["email"] = c_idx
            break
    if header_row is None or "reg" not in col_map:
        return {}

    for row in ws.iter_rows(min_row=header_row + 1, values_only=True):
        raw_reg = row[col_map["reg"]] if col_map["reg"] < len(row) else None
        if not raw_reg:
            continue
        reg = normalize_reg_no(str(raw_reg))
        mob_raw = row[col_map["mobile"]] if "mobile" in col_map and col_map["mobile"] < len(row) else None
        email_raw = row[col_map["email"]] if "email" in col_map and col_map["email"] < len(row) else None
        mob = normalize_mobile(str(mob_raw or "")) if mob_raw else None
        email = normalize_email(str(email_raw or "")) if email_raw else None
        contacts[reg] = {
            "mobile_number": mob if mob and MOBILE_REGEX.match(mob) else None,
            "email": email if email and is_valid_email(email) else None,
        }
    return contacts


def _print_series_counts(db) -> None:
    counts = db.execute(
        text(
            "SELECT "
            "  COUNT(*) AS total, "
            "  COUNT(*) FILTER (WHERE registration_number LIKE '24%') AS series_24, "
            "  COUNT(*) FILTER (WHERE registration_number LIKE '25%') AS series_25 "
            "FROM students"
        )
    ).one()
    print(
        f"SQL Verification -> total={counts[0]}, 24-series={counts[1]}, 25-series={counts[2]}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Import missing 24-series students safely.")
    parser.add_argument("--commit", action="store_true", help="Commit inserts inside a DB transaction.")
    args = parser.parse_args()

    master_path = _find_master_excel()
    contacts = _load_team_contact_enrichment()

    wb = load_workbook(master_path, data_only=True)
    ws = wb.active

    header_row = None
    col_map: dict[str, int] = {}
    for r_idx, row in enumerate(ws.iter_rows(min_row=1, max_row=15, values_only=True), start=1):
        norm = [str(c or "").strip().lower() for c in row]
        if any(h in ("reg.no", "reg no", "registration_number", "htno") for h in norm):
            header_row = r_idx
            for c_idx, h in enumerate(norm):
                if h in ("reg.no", "reg no", "registration_number", "htno"):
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
        raise ValueError(f"Could not find Reg.No header in {master_path.name}.")

    total_24_in_excel = 0
    seen_regs: set[str] = set()
    duplicate_regs: list[str] = []
    failed_rows: list[tuple[int, str, str]] = []
    parsed_24: list[dict] = []

    for r_idx, row in enumerate(ws.iter_rows(min_row=header_row + 1, values_only=True), start=header_row + 1):
        if not any(v is not None and str(v).strip() != "" for v in row):
            continue
        raw_reg = row[col_map["reg"]] if col_map["reg"] < len(row) else None
        if raw_reg is None or str(raw_reg).strip() == "":
            continue
        reg = normalize_reg_no(str(raw_reg))
        if not reg.startswith("24"):
            continue
        total_24_in_excel += 1

        if not REG_NO_REGEX.match(reg):
            failed_rows.append((r_idx, reg, "Invalid registration number format"))
            continue
        if reg in seen_regs:
            duplicate_regs.append(reg)
            continue
        seen_regs.add(reg)

        raw_name = row[col_map["name"]] if "name" in col_map and col_map["name"] < len(row) else ""
        name = normalize_name(str(raw_name or ""))
        if not name:
            failed_rows.append((r_idx, reg, "Missing student name"))
            continue

        raw_dob = row[col_map["dob"]] if "dob" in col_map and col_map["dob"] < len(row) else None
        try:
            dob = parse_flexible_dob(raw_dob)
        except Exception as exc:
            failed_rows.append((r_idx, reg, f"Invalid DOB: {exc}"))
            continue

        raw_sec = row[col_map["section"]] if "section" in col_map and col_map["section"] < len(row) else None
        section = str(raw_sec).strip().upper() if raw_sec and str(raw_sec).strip() else None
        if section and not SECTION_REGEX.match(section):
            failed_rows.append((r_idx, reg, f"Invalid section '{section}'"))
            continue

        raw_gender = row[col_map["gender"]] if "gender" in col_map and col_map["gender"] < len(row) else None
        g_low = str(raw_gender or "").strip().lower()
        gender = "Male" if g_low in ("m", "male") else "Female" if g_low in ("f", "female") else None

        cgpa: Decimal | None = None
        raw_cgpa = row[col_map["cgpa"]] if "cgpa" in col_map and col_map["cgpa"] < len(row) else None
        if raw_cgpa is not None and str(raw_cgpa).strip() != "":
            try:
                cgpa = validate_cgpa_value(raw_cgpa)
            except Exception:
                cgpa = None

        extra = contacts.get(reg, {})
        parsed_24.append(
            {
                "registration_number": reg,
                "name": name,
                "date_of_birth": dob,
                "gender": gender,
                "section": section,
                "group_name": resolve_student_group_code(None, section),
                "cgpa": cgpa,
                "mobile_number": extra.get("mobile_number"),
                "email": extra.get("email"),
            }
        )

    with SessionLocal() as db:
        print("=== Before Import ===")
        _print_series_counts(db)

        existing_regs = {r[0] for r in db.execute(text("SELECT registration_number FROM students")).all()}
        existing_24 = [rec for rec in parsed_24 if rec["registration_number"] in existing_regs]
        to_insert = [rec for rec in parsed_24 if rec["registration_number"] not in existing_regs]

        inserted = 0
        if args.commit and to_insert:
            try:
                for rec in to_insert:
                    db.add(
                        Student(
                            registration_number=rec["registration_number"],
                            name=rec["name"],
                            date_of_birth=rec["date_of_birth"],
                            password_hash=hash_secret(format_dob_ddmmyyyy(rec["date_of_birth"])),
                            is_password_set=False,
                            gender=rec["gender"],
                            mobile_number=rec["mobile_number"],
                            email=rec["email"],
                            cgpa=rec["cgpa"],
                            branch="CSE",
                            year="III Year",
                            academic_year="2026-27",
                            semester="III-II",
                            section=rec["section"],
                            group_name=rec["group_name"],
                        )
                    )
                    inserted += 1
                db.commit()
            except Exception:
                db.rollback()
                raise

        print("\n=== 24-Series Import Report ===")
        print(f"Excel source: {master_path.name}")
        print(f"Total 24-series records in Excel: {total_24_in_excel}")
        print(f"Successfully inserted records: {inserted if args.commit else 0} (pending insert: {len(to_insert)})")
        print(f"Already existing records: {len(existing_24)}")
        print(f"Failed records: {len(failed_rows)}")
        print(f"Duplicate registration numbers: {len(duplicate_regs)}")
        if failed_rows:
            print("Failed details:", failed_rows[:20])
        if duplicate_regs:
            print("Duplicate reg numbers:", duplicate_regs[:20])

        print("\n=== After Import ===")
        _print_series_counts(db)
        if not args.commit:
            print("\n[DRY RUN] Re-run with --commit to insert the missing 24-series students.")


if __name__ == "__main__":
    main()
