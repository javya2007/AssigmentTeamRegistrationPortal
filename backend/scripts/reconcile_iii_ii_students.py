"""Reconcile III-II_Student_Nominal_Rolls_with_CGPA Excel against PostgreSQL students table.

Usage:
  Phase 1 & 2 (read-only report, default):
    .\.venv\Scripts\python.exe scripts\reconcile_iii_ii_students.py

  Phase 3 & 4 (insert missing students only, after reviewing report):
    .\.venv\Scripts\python.exe scripts\reconcile_iii_ii_students.py --commit

  Optional: also sync conflicting DOBs (only if explicitly approved):
    .\.venv\Scripts\python.exe scripts\reconcile_iii_ii_students.py --commit --sync-dob
"""

from __future__ import annotations

import argparse
from decimal import Decimal
from pathlib import Path
import sys

from openpyxl import load_workbook

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database import SessionLocal
from app.models import Student
from app.security import hash_secret
from app.services.validation import (
    format_dob_ddmmyyyy,
    normalize_name,
    normalize_reg_no,
    parse_flexible_dob,
    resolve_student_group_code,
    validate_cgpa_value,
)

CANDIDATE_FILES = (
    BACKEND_DIR / "data" / "III-II_Student_Nominal_Rolls_with_CGPA (1).xlsx",
    BACKEND_DIR / "data" / "III-II_Student_Nominal_Rolls_with_CGPA.xlsx",
)


def _find_excel_file() -> Path:
    for p in CANDIDATE_FILES:
        if p.is_file():
            return p
    raise FileNotFoundError(
        "Could not find III-II_Student_Nominal_Rolls_with_CGPA.xlsx in backend/data/."
    )


def _load_excel_students(path: Path) -> tuple[int, dict[str, dict], list[tuple[int, str]]]:
    wb = load_workbook(path, data_only=True)
    ws = wb.active

    header_row = None
    col_map: dict[str, int] = {}
    for r_idx, row in enumerate(ws.iter_rows(min_row=1, max_row=15, values_only=True), start=1):
        normalized = [str(c or "").strip().lower() for c in row]
        if any(h in ("reg.no", "reg no", "registration_number", "htno") for h in normalized):
            header_row = r_idx
            for c_idx, h in enumerate(normalized):
                if h in ("reg.no", "reg no", "registration_number", "htno"):
                    col_map["reg_no"] = c_idx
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

    if header_row is None or "reg_no" not in col_map:
        raise ValueError(f"Could not locate header row with Reg.No in {path.name}.")

    total_rows = 0
    by_reg: dict[str, dict] = {}
    duplicates: list[tuple[int, str]] = []

    for r_idx, row in enumerate(ws.iter_rows(min_row=header_row + 1, values_only=True), start=header_row + 1):
        if not any(v is not None and str(v).strip() != "" for v in row):
            continue
        raw_reg = row[col_map["reg_no"]] if col_map["reg_no"] < len(row) else None
        if raw_reg is None or str(raw_reg).strip() == "":
            continue
        total_rows += 1
        reg = normalize_reg_no(str(raw_reg))
        if reg in by_reg:
            duplicates.append((r_idx, reg))
            continue

        raw_name = row[col_map["name"]] if "name" in col_map and col_map["name"] < len(row) else ""
        raw_gender = row[col_map["gender"]] if "gender" in col_map and col_map["gender"] < len(row) else None
        raw_dob = row[col_map["dob"]] if "dob" in col_map and col_map["dob"] < len(row) else None
        raw_sec = row[col_map["section"]] if "section" in col_map and col_map["section"] < len(row) else None
        raw_cgpa = row[col_map["cgpa"]] if "cgpa" in col_map and col_map["cgpa"] < len(row) else None

        parsed_dob = parse_flexible_dob(raw_dob) if raw_dob is not None and str(raw_dob).strip() != "" else None
        cgpa_val: Decimal | None = None
        if raw_cgpa is not None and str(raw_cgpa).strip() != "":
            cgpa_val = validate_cgpa_value(raw_cgpa)

        section = str(raw_sec).strip().upper() if raw_sec and str(raw_sec).strip() else None
        gender = str(raw_gender).strip().title() if raw_gender and str(raw_gender).strip() else None

        by_reg[reg] = {
            "registration_number": reg,
            "name": normalize_name(str(raw_name or "")),
            "gender": gender,
            "date_of_birth": parsed_dob,
            "section": section,
            "cgpa": cgpa_val,
        }

    return total_rows, by_reg, duplicates


def main() -> None:
    parser = argparse.ArgumentParser(description="Reconcile III-II student Excel with PostgreSQL.")
    parser.add_argument("--commit", action="store_true", help="Insert missing students into PostgreSQL.")
    parser.add_argument("--sync-dob", action="store_true", help="Also update conflicting DOBs when --commit is set.")
    args = parser.parse_args()

    excel_path = _find_excel_file()
    total_rows, excel_by_reg, excel_dups = _load_excel_students(excel_path)

    with SessionLocal() as db:
        db_students = {st.registration_number: st for st in db.query(Student).all()}

        missing_regs = sorted(set(excel_by_reg.keys()) - set(db_students.keys()))
        extra_regs = sorted(set(db_students.keys()) - set(excel_by_reg.keys()))
        matching_regs = sorted(set(excel_by_reg.keys()) & set(db_students.keys()))

        conflicts: list[tuple[str, list[str]]] = []
        dob_conflicts: list[str] = []

        for reg in matching_regs:
            ex = excel_by_reg[reg]
            st = db_students[reg]
            diffs: list[str] = []
            if ex["name"] and st.name != ex["name"]:
                diffs.append(f"name: DB='{st.name}' vs Excel='{ex['name']}'")
            if ex["gender"] and st.gender != ex["gender"]:
                diffs.append(f"gender: DB='{st.gender}' vs Excel='{ex['gender']}'")
            if ex["date_of_birth"] and st.date_of_birth != ex["date_of_birth"]:
                diffs.append(f"dob: DB='{st.date_of_birth}' vs Excel='{ex['date_of_birth']}'")
                dob_conflicts.append(reg)
            if ex["section"] and st.section != ex["section"]:
                diffs.append(f"section: DB='{st.section}' vs Excel='{ex['section']}'")
            if ex["cgpa"] is not None and (st.cgpa is None or abs(st.cgpa - ex["cgpa"]) > Decimal("0.0001")):
                diffs.append(f"cgpa: DB='{st.cgpa}' vs Excel='{ex['cgpa']}'")
            if diffs:
                conflicts.append((reg, diffs))

        print(f"Excel file: {excel_path}")
        print(f"Excel total rows: {total_rows}")
        print(f"Excel unique registration count: {len(excel_by_reg)}")
        print(f"Excel duplicate rows skipped: {len(excel_dups)}")
        print(f"Database record count: {len(db_students)}")
        print(f"Matching students: {len(matching_regs)}")
        print(f"Missing in DB: {len(missing_regs)}")
        print(f"Extra in DB (not in Excel): {len(extra_regs)}")
        print(f"Matching students with field differences: {len(conflicts)} (DOB diffs: {len(dob_conflicts)})")

        if missing_regs:
            print("\n--- Missing DB Students ---")
            for reg in missing_regs:
                ex = excel_by_reg[reg]
                print(f"  {reg} | {ex['name']} | {ex['gender']} | {ex['date_of_birth']} | {ex['section']} | {ex['cgpa']}")

        if extra_regs:
            print("\n--- Extra DB Students ---")
            for reg in extra_regs[:50]:
                st = db_students[reg]
                print(f"  {reg} | {st.name} | {st.section}")

        if conflicts:
            print("\n--- Field Conflicts (first 50) ---")
            for reg, diffs in conflicts[:50]:
                print(f"  {reg}: " + "; ".join(diffs))

        if not args.commit:
            print("\n[DRY RUN] No database changes were made. Re-run with --commit to insert missing students.")
            return

        inserted = 0
        for reg in missing_regs:
            ex = excel_by_reg[reg]
            if ex["date_of_birth"] is None:
                continue
            db.add(
                Student(
                    registration_number=reg,
                    name=ex["name"],
                    date_of_birth=ex["date_of_birth"],
                    password_hash=hash_secret(format_dob_ddmmyyyy(ex["date_of_birth"])),
                    is_password_set=False,
                    gender=ex["gender"],
                    cgpa=ex["cgpa"],
                    branch="CSE",
                    year="III Year",
                    academic_year="2026-27",
                    semester="III-II",
                    section=ex["section"],
                    group_name=resolve_student_group_code(None, ex["section"]),
                )
            )
            inserted += 1

        dob_updated = 0
        if args.sync_dob:
            for reg in dob_conflicts:
                ex = excel_by_reg[reg]
                st = db_students[reg]
                st.date_of_birth = ex["date_of_birth"]
                st.password_hash = hash_secret(format_dob_ddmmyyyy(ex["date_of_birth"]))
                dob_updated += 1

        db.commit()
        print(f"\n[COMMITTED] Inserted {inserted} missing student(s); updated {dob_updated} DOB(s).")


if __name__ == "__main__":
    main()
