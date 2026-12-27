from __future__ import annotations

from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
import re
from typing import Any

import openpyxl
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import Student, Team, TeamMember

BACKEND_DIR = Path(__file__).resolve().parents[2]
DEFAULT_NOMINAL_PATH = BACKEND_DIR / "data" / "II_II Nominal list.xlsx"
DEFAULT_TEAMS_PATH = BACKEND_DIR / "data" / "II-II Complete_Team_Details (1).xlsx"

_LEADER_TAG_RE = re.compile(r"\(\s*leader\s*\)", re.IGNORECASE)


def _norm_reg(val: Any) -> str:
    if val is None:
        return ""
    return re.sub(r"\s+", "", str(val).strip().upper())


def _clean_str(val: Any) -> str:
    if val is None:
        return ""
    return " ".join(str(val).strip().split())


def _clean_student_name(val: Any) -> tuple[str, bool]:
    raw = _clean_str(val)
    is_leader = bool(_LEADER_TAG_RE.search(raw))
    cleaned = _clean_str(_LEADER_TAG_RE.sub("", raw))
    return cleaned, is_leader


def _parse_decimal(val: Any) -> Decimal | None:
    if val is None:
        return None
    s = str(val).strip()
    if not s:
        return None
    try:
        return Decimal(s)
    except (InvalidOperation, ValueError):
        return None


def _normalize_mobile(val: Any) -> str:
    if val is None:
        return ""
    s = str(val).strip()
    if s.endswith(".0") and s[:-2].isdigit():
        s = s[:-2]
    digits = re.sub(r"\D+", "", s)
    if len(digits) > 10 and digits.startswith("91"):
        digits = digits[-10:]
    return digits or s


def _normalize_url(val: Any) -> str:
    s = _clean_str(val)
    if not s:
        return ""
    if not re.match(r"^https?://", s, re.IGNORECASE):
        return f"https://{s}"
    return s


def _student_group_from_section(section: str) -> str | None:
    sec = section.strip().upper()
    if sec in ("A1", "A2", "A3"):
        return "A"
    if sec in ("A4", "A5", "A6"):
        return "B"
    return None


def _team_group_from_section(section: str) -> str:
    sec = section.strip().upper()
    if sec in ("A1", "A2", "A3"):
        return "Group A"
    return "Group B"


def _load_nominal_rows(nominal_path: Path) -> list[dict[str, Any]]:
    wb = openpyxl.load_workbook(nominal_path, data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    header_idx = None
    for idx, r in enumerate(rows[:10]):
        vals = [_clean_str(c).lower() for c in r if c is not None]
        if any("htno" in v or "reg" in v for v in vals) and any("name" in v for v in vals):
            header_idx = idx
            break
    if header_idx is None:
        raise ValueError(f"Could not locate header row in {nominal_path.name}")

    headers = [_clean_str(c) for c in rows[header_idx]]
    parsed: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in rows[header_idx + 1 :]:
        if all(c is None or str(c).strip() == "" for c in row):
            continue
        row_map = {headers[i]: (row[i] if i < len(row) else None) for i in range(len(headers))}
        reg = _norm_reg(row_map.get("HTNO"))
        name = _clean_str(row_map.get("Name"))
        if not reg or reg in seen:
            continue
        seen.add(reg)
        parsed.append(
            {
                "registration_number": reg,
                "name": name,
                "gender": _clean_str(row_map.get("Gender")),
                "cgpa": _parse_decimal(row_map.get("CGPA")),
                "credits": _parse_decimal(row_map.get("Credits")),
                "section": _clean_str(row_map.get("Section")).upper(),
            }
        )
    return parsed


def _load_team_groups(teams_path: Path) -> dict[str, list[dict[str, Any]]]:
    wb = openpyxl.load_workbook(teams_path, data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    header_idx = None
    for idx, r in enumerate(rows[:10]):
        vals = [_clean_str(c).lower() for c in r if c is not None]
        if any("team" in v for v in vals) and any("reg" in v for v in vals):
            header_idx = idx
            break
    if header_idx is None:
        raise ValueError(f"Could not locate header row in {teams_path.name}")

    headers = [_clean_str(c) for c in rows[header_idx]]
    teams: dict[str, list[dict[str, Any]]] = defaultdict(list)
    current_team = ""

    for row in rows[header_idx + 1 :]:
        if all(c is None or str(c).strip() == "" for c in row):
            continue
        row_map = {headers[i]: (row[i] if i < len(row) else None) for i in range(len(headers))}
        tnum = _clean_str(row_map.get("Team Number")).upper()
        if tnum:
            current_team = tnum
        reg = _norm_reg(row_map.get("Registration Number"))
        raw_name = row_map.get("Student Name")
        if not reg or not current_team:
            continue
        cleaned_name, is_leader = _clean_student_name(raw_name)
        teams[current_team].append(
            {
                "team_number": current_team,
                "registration_number": reg,
                "student_name": cleaned_name,
                "is_leader": is_leader,
                "mobile_number": _normalize_mobile(row_map.get("Mobile Number")),
                "email": _clean_str(row_map.get("Email ID")).lower(),
                "gender": _clean_str(row_map.get("Gender")),
                "cgpa": _parse_decimal(row_map.get("CGPA")),
                "section": _clean_str(row_map.get("Section")).upper(),
                "github_url": _normalize_url(row_map.get("GitHub Link")),
                "linkedin_url": _normalize_url(row_map.get("LinkedIn Link")),
            }
        )
    return dict(teams)


def run_ii_ii_import(
    db: Session,
    *,
    nominal_path: Path = DEFAULT_NOMINAL_PATH,
    teams_path: Path = DEFAULT_TEAMS_PATH,
) -> dict[str, Any]:
    nominal_rows = _load_nominal_rows(nominal_path)
    team_groups = _load_team_groups(teams_path)

    existing_students: dict[str, Student] = {
        s.registration_number.upper(): s
        for s in db.query(Student).all()
    }
    existing_teams: dict[str, Team] = {
        t.team_number.upper(): t
        for t in db.query(Team).all()
    }
    existing_member_regs: set[str] = {
        r[0].upper()
        for r in db.query(TeamMember.registration_number).all()
    }

    students_updated = 0
    students_missing_dob: list[str] = []
    teams_inserted = 0
    teams_skipped = 0
    members_inserted = 0
    size_counts: Counter[int] = Counter()

    try:
        # 1. Update existing II-II students (preserve DOB, password_hash, and existing contact info)
        for row in nominal_rows:
            reg = row["registration_number"]
            student = existing_students.get(reg)
            if student is None:
                students_missing_dob.append(reg)
                continue

            student.year = "II Year"
            student.semester = "II-II"
            student.academic_year = "II-II"
            if row["name"]:
                student.name = row["name"]
            if row["gender"] in ("Male", "Female"):
                student.gender = row["gender"]
            if row["section"] in ("A1", "A2", "A3", "A4", "A5", "A6"):
                student.section = row["section"]
                grp = _student_group_from_section(row["section"])
                if grp:
                    student.group_name = grp
            if row["cgpa"] is not None:
                student.cgpa = row["cgpa"]
            if row["credits"] is not None:
                student.credits = row["credits"]
            students_updated += 1

        db.flush()

        # 2. Import II-II teams and team members idempotently
        for team_number, members in team_groups.items():
            if team_number in existing_teams:
                teams_skipped += 1
                continue
            if any(m["registration_number"] in existing_member_regs for m in members):
                teams_skipped += 1
                continue
            if not (2 <= len(members) <= 4):
                teams_skipped += 1
                continue

            resolved_students: list[tuple[dict[str, Any], Student]] = []
            missing_student = False
            for m in members:
                st = existing_students.get(m["registration_number"])
                if st is None:
                    missing_student = True
                    break
                resolved_students.append((m, st))
            if missing_student:
                teams_skipped += 1
                continue

            leader_pair = next(
                ((m, st) for m, st in resolved_students if m["is_leader"]),
                resolved_students[0],
            )
            leader_section = leader_pair[0]["section"] or leader_pair[1].section or "A1"
            team_group = _team_group_from_section(leader_section)

            team = Team(
                team_number=team_number,
                group_name=team_group,
                team_size=len(resolved_students),
                leader_student_id=leader_pair[1].id,
                is_locked=True,
                approval_status="PENDING",
            )
            db.add(team)
            db.flush()
            existing_teams[team_number] = team
            teams_inserted += 1
            size_counts[len(resolved_students)] += 1

            for idx, (m, st) in enumerate(resolved_students, start=1):
                is_leader = st.id == leader_pair[1].id
                sec = m["section"] or st.section or "A1"
                gender = m["gender"] or st.gender or "Male"
                if m["mobile_number"] and not st.mobile_number:
                    st.mobile_number = m["mobile_number"]
                if m["email"] and not st.email:
                    st.email = m["email"]

                tm = TeamMember(
                    team_id=team.id,
                    student_id=st.id,
                    is_leader=is_leader,
                    member_order=idx,
                    student_name=m["student_name"] or st.name,
                    registration_number=st.registration_number,
                    gender=gender,
                    mobile_number=m["mobile_number"],
                    email=m["email"],
                    cgpa=m["cgpa"] if m["cgpa"] is not None else st.cgpa,
                    section=sec,
                    group_name=_team_group_from_section(sec),
                    github_url=m["github_url"],
                    linkedin_url=m["linkedin_url"],
                )
                db.add(tm)
                existing_member_regs.add(st.registration_number.upper())
                members_inserted += 1

        db.commit()
    except Exception:
        db.rollback()
        raise

    return {
        "nominal_count": len(nominal_rows),
        "students_updated": students_updated,
        "students_missing_dob": students_missing_dob,
        "teams_in_excel": len(team_groups),
        "teams_inserted": teams_inserted,
        "teams_skipped": teams_skipped,
        "members_inserted": members_inserted,
        "size_counts": dict(size_counts),
    }
