from __future__ import annotations

import csv
from datetime import date
from decimal import Decimal, InvalidOperation
from io import BytesIO, StringIO
import re
from typing import Any

from openpyxl import load_workbook
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.cache import cache_delete
from app.models import Admin, Student, StudentImportLog
from app.schemas import (
    BatchStudentImportRejectedRow,
    BatchStudentImportResponse,
    StudentImportChangePreview,
)
from app.security import hash_secret
from app.services.validation import (
    MOBILE_REGEX,
    REG_NO_REGEX,
    SECTION_REGEX,
    format_cgpa_display,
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

BATCH_CONFIG = {
    "III-II CSE": {
        "year": "III Year",
        "semester": "III-II",
        "academic_year": "2026-27",
        "branch": "CSE",
    },
    "II-II CSE": {
        "year": "II Year",
        "semester": "II-II",
        "academic_year": "2026-27",
        "branch": "CSE",
    },
}

BATCH_HEADER_ALIASES: dict[str, str] = {
    "htno": "registration_number",
    "ht_no": "registration_number",
    "hall_ticket_no": "registration_number",
    "hallticket_no": "registration_number",
    "registration_number": "registration_number",
    "reg_no": "registration_number",
    "regno": "registration_number",
    "regd_no": "registration_number",
    "redg_no": "registration_number",
    "redgno": "registration_number",
    "roll_no": "registration_number",
    "roll_number": "registration_number",
    "student_id": "registration_number",
    "name": "name",
    "student_name": "name",
    "name_of_the_student": "name",
    "full_name": "name",
    "gender": "gender",
    "sex": "gender",
    "dob": "date_of_birth",
    "date_of_birth": "date_of_birth",
    "birth_date": "date_of_birth",
    "mobile": "mobile_number",
    "mobile_number": "mobile_number",
    "phone": "mobile_number",
    "phone_number": "mobile_number",
    "email": "email",
    "email_id": "email",
    "cgpa": "cgpa",
    "gpa": "cgpa",
    "credits": "credits",
    "total_credits": "credits",
    "section": "section",
    "sec": "section",
}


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


def _read_tabular_rows(filename: str, content: bytes) -> list[tuple[int, dict[str, Any]]]:
    lower = (filename or "").lower()
    if lower.endswith(".csv"):
        text_content = content.decode("utf-8-sig", errors="replace")
        reader = list(csv.reader(StringIO(text_content)))
        raw_rows = [(idx + 1, row) for idx, row in enumerate(reader)]
    elif lower.endswith((".xlsx", ".xlsm")):
        wb = load_workbook(BytesIO(content), data_only=True)
        ws = wb.active
        raw_rows = [
            (idx + 1, list(row))
            for idx, row in enumerate(ws.iter_rows(values_only=True))
        ]
    else:
        raise ValueError("Unsupported file format. Please upload .xlsx, .xlsm, or .csv files.")

    header_idx: int | None = None
    col_map: dict[int, str] = {}
    for pos, (_, row_vals) in enumerate(raw_rows[:15]):
        candidate: dict[int, str] = {}
        for c_idx, cell_val in enumerate(row_vals):
            key = BATCH_HEADER_ALIASES.get(_norm_header(cell_val))
            if key:
                candidate[c_idx] = key
        if "registration_number" in candidate.values():
            header_idx = pos
            col_map = candidate
            break

    if header_idx is None:
        raise ValueError(
            f"Could not detect HTNO / Registration Number column in {filename}."
        )

    parsed: list[tuple[int, dict[str, Any]]] = []
    for row_num, row_vals in raw_rows[header_idx + 1 :]:
        if not any(v is not None and str(v).strip() != "" for v in row_vals):
            continue
        item: dict[str, Any] = {}
        for c_idx, field_name in col_map.items():
            if c_idx < len(row_vals):
                item[field_name] = row_vals[c_idx]
        parsed.append((row_num, item))
    return parsed


def _parse_gender(val: Any) -> str | None:
    s = _clean_str(val)
    if not s:
        return None
    low = s.lower()
    if low in ("m", "male", "boy"):
        return "Male"
    if low in ("f", "female", "girl"):
        return "Female"
    return None


def _parse_credits(val: Any) -> Decimal | None:
    s = _clean_str(val)
    if not s:
        return None
    try:
        d = Decimal(s).quantize(Decimal("0.01"))
        return d if d >= 0 else None
    except (InvalidOperation, ValueError):
        return None


def process_batch_student_import(
    db: Session,
    *,
    batch: str,
    nominal_filename: str,
    nominal_content: bytes,
    dob_filename: str,
    dob_content: bytes,
    dry_run: bool = True,
    admin: Admin | None = None,
) -> BatchStudentImportResponse:
    if batch not in BATCH_CONFIG:
        raise ValueError("Batch must be 'III-II CSE' or 'II-II CSE'.")

    cfg = BATCH_CONFIG[batch]
    nominal_rows = _read_tabular_rows(nominal_filename, nominal_content)
    dob_rows = _read_tabular_rows(dob_filename, dob_content)

    rejected_rows: list[BatchStudentImportRejectedRow] = []
    duplicate_count = 0

    # 1. Index & validate Nominal List
    nominal_by_reg: dict[str, tuple[int, dict[str, Any]]] = {}
    for row_num, raw in nominal_rows:
        reg_raw = _clean_str(raw.get("registration_number"))
        if not reg_raw:
            rejected_rows.append(
                BatchStudentImportRejectedRow(
                    source="NOMINAL",
                    row_number=row_num,
                    reason="Missing HTNO / Registration Number.",
                )
            )
            continue
        reg = normalize_reg_no(reg_raw)
        if not REG_NO_REGEX.match(reg):
            rejected_rows.append(
                BatchStudentImportRejectedRow(
                    source="NOMINAL",
                    row_number=row_num,
                    registration_number=reg,
                    reason="Invalid Registration Number format.",
                )
            )
            continue
        if reg in nominal_by_reg:
            duplicate_count += 1
            rejected_rows.append(
                BatchStudentImportRejectedRow(
                    source="NOMINAL",
                    row_number=row_num,
                    registration_number=reg,
                    reason="Duplicate Registration Number in Nominal List.",
                )
            )
            continue
        name_raw = _clean_str(raw.get("name"))
        if not name_raw or not is_valid_student_name(normalize_name(name_raw)):
            rejected_rows.append(
                BatchStudentImportRejectedRow(
                    source="NOMINAL",
                    row_number=row_num,
                    registration_number=reg,
                    student_name=name_raw,
                    reason="Missing or invalid student name.",
                )
            )
            continue
        sec_raw = _clean_str(raw.get("section"))
        if sec_raw and not SECTION_REGEX.match(sec_raw.upper()):
            rejected_rows.append(
                BatchStudentImportRejectedRow(
                    source="NOMINAL",
                    row_number=row_num,
                    registration_number=reg,
                    student_name=name_raw,
                    reason=f"Invalid section '{sec_raw}' (expected A1-A6).",
                )
            )
            continue
        nominal_by_reg[reg] = (row_num, raw)

    # 2. Index & validate DOB List
    dob_by_reg: dict[str, tuple[int, date]] = {}
    for row_num, raw in dob_rows:
        reg_raw = _clean_str(raw.get("registration_number"))
        if not reg_raw:
            rejected_rows.append(
                BatchStudentImportRejectedRow(
                    source="DOB",
                    row_number=row_num,
                    reason="Missing HTNO / Registration Number.",
                )
            )
            continue
        reg = normalize_reg_no(reg_raw)
        if not REG_NO_REGEX.match(reg):
            rejected_rows.append(
                BatchStudentImportRejectedRow(
                    source="DOB",
                    row_number=row_num,
                    registration_number=reg,
                    reason="Invalid Registration Number format.",
                )
            )
            continue
        if reg in dob_by_reg:
            duplicate_count += 1
            rejected_rows.append(
                BatchStudentImportRejectedRow(
                    source="DOB",
                    row_number=row_num,
                    registration_number=reg,
                    reason="Duplicate Registration Number in DOB List.",
                )
            )
            continue
        dob_val = raw.get("date_of_birth")
        if dob_val is None or str(dob_val).strip() == "":
            rejected_rows.append(
                BatchStudentImportRejectedRow(
                    source="DOB",
                    row_number=row_num,
                    registration_number=reg,
                    reason="Missing Date of Birth.",
                )
            )
            continue
        try:
            parsed_dob = parse_flexible_dob(dob_val)
        except ValueError as exc:
            rejected_rows.append(
                BatchStudentImportRejectedRow(
                    source="DOB",
                    row_number=row_num,
                    registration_number=reg,
                    reason=f"Invalid DOB format: {exc}",
                )
            )
            continue
        dob_by_reg[reg] = (row_num, parsed_dob)

    # 3. Validated JOIN between Nominal and DOB lists
    unmatched_nominal_count = 0
    unmatched_dob_count = 0
    matched_records: list[tuple[str, dict[str, Any], date]] = []

    for reg, (nom_row_num, nom_raw) in nominal_by_reg.items():
        if reg not in dob_by_reg:
            unmatched_nominal_count += 1
            rejected_rows.append(
                BatchStudentImportRejectedRow(
                    source="JOIN",
                    row_number=nom_row_num,
                    registration_number=reg,
                    student_name=_clean_str(nom_raw.get("name")),
                    reason="Unmatched in DOB List (missing DOB record).",
                )
            )
            continue
        _, parsed_dob = dob_by_reg[reg]
        matched_records.append((reg, nom_raw, parsed_dob))

    for reg, (dob_row_num, _) in dob_by_reg.items():
        if reg not in nominal_by_reg:
            unmatched_dob_count += 1
            rejected_rows.append(
                BatchStudentImportRejectedRow(
                    source="JOIN",
                    row_number=dob_row_num,
                    registration_number=reg,
                    reason="Unmatched in Nominal List (missing student nominal record).",
                )
            )

    # 4. Compare against existing DB records & prepare preview/commit
    existing_students: dict[str, Student] = {}
    if matched_records:
        regs = [r for r, _, _ in matched_records]
        for st in db.query(Student).filter(Student.registration_number.in_(regs)).all():
            existing_students[st.registration_number] = st

    inserted_count = 0
    updated_count = 0
    unchanged_count = 0
    preview_changes: list[StudentImportChangePreview] = []

    for reg, raw, parsed_dob in matched_records:
        name = normalize_name(_clean_str(raw.get("name")) or "")
        gender = _parse_gender(raw.get("gender"))
        sec_raw = _clean_str(raw.get("section"))
        section = sec_raw.upper() if sec_raw else None
        group_code = resolve_student_group_code(None, section) if section else None

        mob_raw = _clean_str(raw.get("mobile_number"))
        mobile = normalize_mobile(mob_raw) if mob_raw else None
        if mobile and not MOBILE_REGEX.match(mobile):
            mobile = None

        email_raw = _clean_str(raw.get("email"))
        email = normalize_email(email_raw) if email_raw else None
        if email and not is_valid_email(email):
            email = None

        cgpa_raw = _clean_str(raw.get("cgpa"))
        cgpa: Decimal | None = None
        if cgpa_raw is not None:
            try:
                cgpa = validate_cgpa_value(cgpa_raw)
            except Exception:
                cgpa = None

        credits = _parse_credits(raw.get("credits"))

        existing = existing_students.get(reg)
        if existing is None:
            inserted_count += 1
            preview_changes.append(
                StudentImportChangePreview(
                    registration_number=reg,
                    name=name,
                    action="INSERT",
                    section=section,
                    branch=cfg["branch"],
                    year=cfg["year"],
                    new_cgpa=float(cgpa) if cgpa is not None else None,
                    new_cgpa_display=format_cgpa_display(cgpa),
                    changed_fields=["new_student"],
                )
            )
            if not dry_run:
                db.add(
                    Student(
                        registration_number=reg,
                        name=name,
                        date_of_birth=parsed_dob,
                        password_hash=hash_secret(format_dob_ddmmyyyy(parsed_dob)),
                        is_password_set=False,
                        gender=gender,
                        mobile_number=mobile,
                        email=email,
                        cgpa=cgpa,
                        credits=credits,
                        branch=cfg["branch"],
                        year=cfg["year"],
                        academic_year=cfg["academic_year"],
                        semester=cfg["semester"],
                        section=section,
                        group_name=group_code,
                    )
                )
        else:
            changed_fields: list[str] = []
            prev_cgpa = float(existing.cgpa) if existing.cgpa is not None else None
            prev_cgpa_disp = format_cgpa_display(existing.cgpa)

            if existing.name != name:
                changed_fields.append("name")
                if not dry_run:
                    existing.name = name
            if existing.date_of_birth != parsed_dob:
                changed_fields.append("date_of_birth")
                if not dry_run:
                    existing.date_of_birth = parsed_dob
                    existing.password_hash = hash_secret(format_dob_ddmmyyyy(parsed_dob))
            if gender and existing.gender != gender:
                changed_fields.append("gender")
                if not dry_run:
                    existing.gender = gender
            if section and existing.section != section:
                changed_fields.append("section")
                if not dry_run:
                    existing.section = section
                    existing.group_name = group_code
            if mobile and not existing.mobile_number:
                changed_fields.append("mobile_number")
                if not dry_run:
                    existing.mobile_number = mobile
            if email and not existing.email:
                changed_fields.append("email")
                if not dry_run:
                    existing.email = email
            if cgpa is not None and existing.cgpa != cgpa:
                changed_fields.append("cgpa")
                if not dry_run:
                    existing.cgpa = cgpa
            if credits is not None and existing.credits != credits:
                changed_fields.append("credits")
                if not dry_run:
                    existing.credits = credits
            if existing.year != cfg["year"]:
                changed_fields.append("year")
                if not dry_run:
                    existing.year = cfg["year"]
            if existing.semester != cfg["semester"]:
                changed_fields.append("semester")
                if not dry_run:
                    existing.semester = cfg["semester"]
            if existing.academic_year != cfg["academic_year"]:
                changed_fields.append("academic_year")
                if not dry_run:
                    existing.academic_year = cfg["academic_year"]

            if changed_fields:
                updated_count += 1
                preview_changes.append(
                    StudentImportChangePreview(
                        registration_number=reg,
                        name=name,
                        action="UPDATE",
                        section=section or existing.section,
                        branch=cfg["branch"],
                        year=cfg["year"],
                        previous_cgpa=prev_cgpa,
                        new_cgpa=float(cgpa) if cgpa is not None else prev_cgpa,
                        previous_cgpa_display=prev_cgpa_disp,
                        new_cgpa_display=format_cgpa_display(cgpa) if cgpa is not None else prev_cgpa_disp,
                        changed_fields=changed_fields,
                    )
                )
            else:
                unchanged_count += 1

    if not dry_run:
        db.add(
            StudentImportLog(
                admin_id=admin.id if admin else None,
                admin_username=admin.username if admin else "system",
                filename=f"{batch}: {nominal_filename} + {dob_filename}"[:255],
                source_type="UPLOAD",
                status="SUCCESS" if not rejected_rows else "PARTIAL",
                total_rows=len(nominal_rows),
                inserted_count=inserted_count,
                updated_count=updated_count,
                unchanged_count=unchanged_count,
                invalid_count=len(rejected_rows),
                duplicate_count=duplicate_count,
                manual_verification_count=unmatched_nominal_count + unmatched_dob_count,
            )
        )
        db.commit()
        cache_delete("admin:stats:v2")

    return BatchStudentImportResponse(
        batch=batch,
        dry_run=dry_run,
        nominal_filename=nominal_filename,
        dob_filename=dob_filename,
        total_nominal_rows=len(nominal_rows),
        total_dob_rows=len(dob_rows),
        matched_count=len(matched_records),
        rejected_count=len(rejected_rows),
        unmatched_nominal_count=unmatched_nominal_count,
        unmatched_dob_count=unmatched_dob_count,
        duplicate_count=duplicate_count,
        inserted_count=inserted_count,
        updated_count=updated_count,
        unchanged_count=unchanged_count,
        preview_changes=preview_changes,
        rejected_rows=rejected_rows,
    )
