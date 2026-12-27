from __future__ import annotations

from io import BytesIO
import re
from typing import Any

from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.cache import cache_delete
from app.models import Admin, Faculty, FacultyAccount, FacultyAuditLog
from app.schemas import FacultySlotsImportResponse
from app.security import hash_secret


def _clean_str(val: Any) -> str:
    return " ".join(str(val or "").strip().split())


def _parse_int_slot(val: Any) -> int | None:
    if val is None:
        return None
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        n = int(val)
        return n if n >= 0 else None
    s = _clean_str(val)
    if s.isdigit():
        return int(s)
    return None


def parse_faculty_slots_excel(content: bytes) -> list[dict[str, Any]]:
    wb = load_workbook(BytesIO(content), data_only=True)
    ws = wb.active

    # Locate S.No / Faculty Name / Designation header row
    header_row = None
    for r_idx in range(1, min(15, (ws.max_row or 0) + 1)):
        row_vals = [_clean_str(ws.cell(r_idx, c).value).lower() for c in range(1, 7)]
        if any("faculty name" in v for v in row_vals):
            header_row = r_idx
            break

    if header_row is None:
        raise ValueError("Could not find 'Faculty Name' header in the Excel workbook.")

    # Data starts after sub-header row ("II Year" / "III Year") if present
    start_row = header_row + 1
    sub_vals = [_clean_str(ws.cell(start_row, c).value).lower() for c in range(1, 7)]
    if any("ii year" in v or "iii year" in v for v in sub_vals):
        start_row += 1

    parsed: list[dict[str, Any]] = []
    for r_idx in range(start_row, (ws.max_row or 0) + 1):
        sno_raw = ws.cell(r_idx, 1).value
        name_raw = _clean_str(ws.cell(r_idx, 2).value)
        desig_raw = _clean_str(ws.cell(r_idx, 3).value)
        ii_raw = ws.cell(r_idx, 4).value
        iii_raw = ws.cell(r_idx, 5).value

        if not sno_raw and not name_raw:
            continue
        if "total strength" in _clean_str(sno_raw).lower() or "total strength" in name_raw.lower():
            break
        if _clean_str(sno_raw).lower().startswith("note"):
            break

        sno = _parse_int_slot(sno_raw)
        if sno is None or not name_raw:
            continue

        ii_str = _clean_str(ii_raw)
        iii_str = _clean_str(iii_raw)
        combined_note = " ".join(p for p in (ii_str, iii_str) if p).strip()

        if "no slots" in combined_note.lower():
            assist_match = re.search(r"(assist\s+to\s+.+)$", combined_note, re.IGNORECASE)
            assist_note = assist_match.group(1).strip() if assist_match else None
            parsed.append(
                {
                    "serial_number": sno,
                    "name": name_raw,
                    "designation": desig_raw or None,
                    "ii_year_capacity": None,
                    "iii_year_capacity": None,
                    "is_eligible_for_selection": False,
                    "assisting_faculty_note": assist_note or "No Slots",
                }
            )
        else:
            ii_cap = _parse_int_slot(ii_raw)
            iii_cap = _parse_int_slot(iii_raw)
            eligible = (ii_cap is not None and ii_cap > 0) or (
                iii_cap is not None and iii_cap > 0
            )
            parsed.append(
                {
                    "serial_number": sno,
                    "name": name_raw,
                    "designation": desig_raw or None,
                    "ii_year_capacity": ii_cap,
                    "iii_year_capacity": iii_cap,
                    "is_eligible_for_selection": eligible,
                    "assisting_faculty_note": None,
                }
            )

    return parsed


def import_faculty_slots_excel(
    db: Session,
    content: bytes,
    *,
    admin: Admin | None = None,
) -> FacultySlotsImportResponse:
    from app.services.faculty_service import (
        INITIAL_FACULTY_PASSWORD,
        generate_unique_faculty_username,
    )

    rows = parse_faculty_slots_excel(content)
    if not rows:
        raise ValueError("No faculty slot rows found in the uploaded Excel file.")

    existing_by_sno = {
        f.original_serial_number: f for f in db.query(Faculty).all()
    }
    existing_by_name = {
        _clean_str(f.name).lower(): f for f in existing_by_sno.values()
    }
    existing_accounts_by_fac_id = {
        acc.faculty_id: acc
        for acc in db.query(FacultyAccount).filter(FacultyAccount.faculty_id.is_not(None)).all()
    }
    existing_usernames = {
        r[0].lower() for r in db.execute(select(FacultyAccount.username)).all()
    }
    initial_pw_hash = hash_secret(INITIAL_FACULTY_PASSWORD)

    imported_count = 0
    updated_count = 0
    unchanged_count = 0
    eligible_count = 0
    no_slots_count = 0
    ii_total = 0
    iii_total = 0
    excluded_names: list[str] = []

    for item in rows:
        sno = item["serial_number"]
        if item["is_eligible_for_selection"]:
            eligible_count += 1
            ii_total += int(item["ii_year_capacity"] or 0)
            iii_total += int(item["iii_year_capacity"] or 0)
        else:
            no_slots_count += 1
            excluded_names.append(item["name"])

        fac = existing_by_sno.get(sno) or existing_by_name.get(item["name"].lower())
        if fac is None:
            fac = Faculty(
                faculty_code=f"FAC{sno:03d}",
                original_serial_number=sno,
                name=item["name"],
                department="CSE",
                designation=item["designation"],
                status="Active",
                ii_year_capacity=item["ii_year_capacity"],
                iii_year_capacity=item["iii_year_capacity"],
                is_eligible_for_selection=item["is_eligible_for_selection"],
                assisting_faculty_note=item["assisting_faculty_note"],
            )
            db.add(fac)
            db.flush()
            imported_count += 1
        else:
            changed = (
                fac.name != item["name"]
                or fac.designation != item["designation"]
                or fac.ii_year_capacity != item["ii_year_capacity"]
                or fac.iii_year_capacity != item["iii_year_capacity"]
                or fac.is_eligible_for_selection != item["is_eligible_for_selection"]
                or fac.assisting_faculty_note != item["assisting_faculty_note"]
            )
            if changed:
                fac.name = item["name"]
                fac.designation = item["designation"]
                fac.ii_year_capacity = item["ii_year_capacity"]
                fac.iii_year_capacity = item["iii_year_capacity"]
                fac.is_eligible_for_selection = item["is_eligible_for_selection"]
                fac.assisting_faculty_note = item["assisting_faculty_note"]
                updated_count += 1
            else:
                unchanged_count += 1

        if fac.id not in existing_accounts_by_fac_id:
            username = generate_unique_faculty_username(db, fac.name)
            while username.lower() in existing_usernames:
                base, domain = username.split("@", 1)
                m = re.match(r"^(.*?)(\d+)$", base)
                next_base = f"{m.group(1)}{int(m.group(2)) + 1}" if m else f"{base}2"
                username = f"{next_base}@{domain}"
            existing_usernames.add(username.lower())
            db.add(
                FacultyAccount(
                    faculty_id=fac.id,
                    faculty_name=fac.name,
                    username=username,
                    password_hash=initial_pw_hash,
                    role="faculty",
                    is_active=True,
                    must_change_password=True,
                )
            )
            existing_accounts_by_fac_id[fac.id] = True  # type: ignore[assignment]

    if admin is not None:
        db.add(
            FacultyAuditLog(
                admin_id=admin.id,
                admin_username=admin.username,
                faculty_id=None,
                action="IMPORT",
                details=(
                    f"Faculty Slots Excel import: {imported_count} imported, {updated_count} updated, "
                    f"{unchanged_count} unchanged (II Year={ii_total}, III Year={iii_total})."
                ),
            )
        )

    db.commit()
    cache_delete("admin:stats:v2", "faculty:dashboard:v1", "faculty:guide_roster:v1")

    return FacultySlotsImportResponse(
        total_rows_read=len(rows),
        eligible_count=eligible_count,
        no_slots_count=no_slots_count,
        imported_count=imported_count,
        updated_count=updated_count,
        unchanged_count=unchanged_count,
        ii_year_total_capacity=ii_total,
        iii_year_total_capacity=iii_total,
        excluded_no_slots_names=excluded_names,
    )
