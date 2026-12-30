from __future__ import annotations

from datetime import datetime
from io import BytesIO
from math import ceil
from typing import Any

from fastapi import HTTPException, status
from openpyxl import Workbook
from openpyxl.styles import Alignment
from openpyxl.utils import get_column_letter
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models import (
    Faculty,
    FacultySelectionHistory,
    FacultyTeamAllocation,
    Student,
    Team,
    TeamMember,
)
from app.services.faculty_report_service import (
    BODY_FONT,
    CELL_BORDER,
    EVEN_ROW_FILL,
    HEADER_FILL,
    HEADER_FONT,
    ODD_ROW_FILL,
)
from app.services.validation import resolve_team_academic_year

SECOND_YEAR = "Second Year"
THIRD_YEAR = "Third Year"


def _normalize_year_filter(raw: str | None) -> str | None:
    if not raw:
        return None
    val = raw.strip().lower()
    if val in ("", "all", "all years", "all academic years"):
        return None
    if val in ("second year", "ii year", "25cse", "2nd year"):
        return SECOND_YEAR
    if val in ("third year", "iii year", "24cse", "3rd year"):
        return THIRD_YEAR
    return None


def _resolve_year(team: Team) -> str:
    yr_label, is_known, _ = resolve_team_academic_year(team.team_number)
    if is_known:
        return yr_label
    leader = getattr(team, "leader", None)
    if leader is not None:
        if (leader.year or "").strip() == "II Year" or (leader.semester or "").strip() == "II-II":
            return SECOND_YEAR
        if (leader.year or "").strip() == "III Year" or (leader.semester or "").strip() == "III-II":
            return THIRD_YEAR
    return THIRD_YEAR


def _map_status(approval_status: str | None, is_final_accepted: bool) -> str:
    raw = (approval_status or "PENDING").strip().upper()
    if raw == "APPROVED":
        return "FINAL ACCEPTED" if is_final_accepted else "APPROVED"
    if raw == "PENDING":
        return "PENDING APPROVAL"
    if raw == "REJECTED":
        return "REJECTED"
    if raw == "CANCELLED":
        return "CANCELLED"
    return raw or "NOT ALLOCATED"


def _format_dt(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt is not None else None


def _format_dt_display(dt: datetime | None) -> str:
    if dt is None:
        return ""
    return dt.strftime("%Y-%m-%d %H:%M UTC")


def _serialize_team_record(
    *,
    team: Team,
    faculty: Faculty,
    approval_status: str,
    approved_at: datetime | None,
    rejected_at: datetime | None,
    rejection_reason: str | None,
    is_final_accepted: bool,
    final_accepted_at: datetime | None,
    source: str,
) -> dict[str, Any]:
    yr = _resolve_year(team)
    members_sorted = sorted(team.members or [], key=lambda m: m.member_order)
    leader = next(
        (
            m
            for m in members_sorted
            if (team.leader_student_id is not None and m.student_id == team.leader_student_id)
            or m.is_leader
        ),
        members_sorted[0] if members_sorted else None,
    )
    status_label = _map_status(approval_status, is_final_accepted)
    return {
        "team_id": team.id,
        "team_number": team.team_number,
        "academic_year": yr,
        "batch_label": "25CSE" if yr == SECOND_YEAR else "24CSE",
        "team_size": int(team.team_size or 0),
        "leader_name": leader.student_name if leader else "",
        "leader_registration_number": leader.registration_number if leader else "",
        "member_student_ids": [int(m.student_id) for m in members_sorted if m.student_id is not None],
        "members": [
            {
                "student_id": int(m.student_id) if m.student_id is not None else None,
                "student_name": m.student_name,
                "registration_number": m.registration_number,
                "section": m.section,
                "email": m.email,
                "is_leader": bool(m.is_leader),
            }
            for m in members_sorted
        ],
        "faculty_id": faculty.id,
        "faculty_name": faculty.name,
        "faculty_code": faculty.faculty_code,
        "raw_approval_status": (approval_status or "PENDING").strip().upper(),
        "approval_status": status_label,
        "approved_at": _format_dt(approved_at),
        "rejected_at": _format_dt(rejected_at),
        "rejection_reason": rejection_reason,
        "is_final_accepted": bool(is_final_accepted),
        "final_acceptance_status": "FINAL ACCEPTED" if is_final_accepted else "NOT FINALIZED",
        "final_accepted_at": _format_dt(final_accepted_at),
        "source": source,
    }


def _matches_filters(
    rec: dict[str, Any],
    *,
    year_filter: str | None = None,
    team_size: int | None = None,
    approval_status: str | None = None,
    final_acceptance_status: str | None = None,
    search: str | None = None,
) -> bool:
    if year_filter and rec["academic_year"] != year_filter:
        return False
    if team_size in (2, 3, 4) and rec["team_size"] != team_size:
        return False
    if approval_status:
        st = approval_status.strip().upper()
        if st and st != "ALL":
            if st == "APPROVED_ALL":
                if rec["raw_approval_status"] != "APPROVED":
                    return False
            elif st in ("FINAL_ACCEPTED", "FINAL ACCEPTED"):
                if not rec["is_final_accepted"]:
                    return False
            elif st in ("APPROVED",):
                if rec["approval_status"] != "APPROVED":
                    return False
            elif st in ("PENDING", "PENDING APPROVAL", "PENDING_APPROVAL"):
                if rec["raw_approval_status"] != "PENDING":
                    return False
            elif st == "REJECTED":
                if rec["raw_approval_status"] != "REJECTED":
                    return False
            elif st == "CANCELLED":
                if rec["raw_approval_status"] != "CANCELLED":
                    return False
    if final_acceptance_status:
        fa = final_acceptance_status.strip().upper()
        if fa and fa != "ALL":
            if fa in ("FINAL_ACCEPTED", "FINAL ACCEPTED", "YES", "FINALIZED") and not rec["is_final_accepted"]:
                return False
            if fa in ("NOT_FINALIZED", "NOT FINALIZED", "NO", "OPEN") and rec["is_final_accepted"]:
                return False
    if search and search.strip():
        q = search.strip().lower()
        haystack = " ".join(
            [
                rec["team_number"],
                rec["leader_name"],
                rec["leader_registration_number"],
                rec["faculty_name"],
                *[m["student_name"] for m in rec["members"]],
                *[m["registration_number"] for m in rec["members"]],
            ]
        ).lower()
        if q not in haystack:
            return False
    return True


def _load_report_dataset(
    db: Session,
    *,
    faculty_id: int | None = None,
) -> tuple[list[Faculty], dict[int, list[dict[str, Any]]]]:
    """Load faculties and deduplicated team records (active allocations + historical rejections) with zero N+1 queries."""
    fac_q = db.query(Faculty).order_by(Faculty.original_serial_number.asc(), Faculty.id.asc())
    if faculty_id is not None:
        fac_q = fac_q.filter(Faculty.id == faculty_id)
    faculties = fac_q.all()
    if faculty_id is not None and not faculties:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Faculty member not found.",
        )

    fac_by_id = {f.id: f for f in faculties}
    records_by_fac: dict[int, list[dict[str, Any]]] = {f.id: [] for f in faculties}
    seen_fac_team: set[tuple[int, int]] = set()

    alloc_q = (
        db.query(FacultyTeamAllocation)
        .options(
            joinedload(FacultyTeamAllocation.team).joinedload(Team.leader),
            joinedload(FacultyTeamAllocation.team).selectinload(Team.members),
        )
    )
    if faculty_id is not None:
        alloc_q = alloc_q.filter(FacultyTeamAllocation.faculty_id == faculty_id)
    for alloc in alloc_q.all():
        fac = fac_by_id.get(alloc.faculty_id)
        team = alloc.team
        if fac is None or team is None:
            continue
        key = (fac.id, team.id)
        seen_fac_team.add(key)
        raw_st = (getattr(team, "approval_status", "PENDING") or "PENDING").strip().upper()
        is_final = bool(getattr(team, "is_final_accepted", False)) and raw_st == "APPROVED"
        records_by_fac[fac.id].append(
            _serialize_team_record(
                team=team,
                faculty=fac,
                approval_status=raw_st,
                approved_at=getattr(team, "approved_at", None),
                rejected_at=getattr(team, "rejected_at", None),
                rejection_reason=getattr(team, "rejection_reason", None),
                is_final_accepted=is_final,
                final_accepted_at=getattr(team, "final_accepted_at", None),
                source="ACTIVE_ALLOCATION",
            )
        )

    # Include rejected teams associated with each faculty from allocation history (no duplicates).
    hist_q = (
        db.query(FacultySelectionHistory)
        .options(
            joinedload(FacultySelectionHistory.team).joinedload(Team.leader),
            joinedload(FacultySelectionHistory.team).selectinload(Team.members),
        )
        .filter(FacultySelectionHistory.approval_status == "REJECTED")
        .order_by(FacultySelectionHistory.decided_at.desc(), FacultySelectionHistory.id.desc())
    )
    if faculty_id is not None:
        hist_q = hist_q.filter(FacultySelectionHistory.faculty_id == faculty_id)
    for h in hist_q.all():
        fac = fac_by_id.get(h.faculty_id)
        team = h.team
        if fac is None or team is None:
            continue
        key = (fac.id, team.id)
        if key in seen_fac_team:
            continue
        seen_fac_team.add(key)
        records_by_fac[fac.id].append(
            _serialize_team_record(
                team=team,
                faculty=fac,
                approval_status="REJECTED",
                approved_at=None,
                rejected_at=h.decided_at or h.created_at,
                rejection_reason=h.rejection_reason,
                is_final_accepted=False,
                final_accepted_at=None,
                source="ALLOCATION_HISTORY",
            )
        )

    return faculties, records_by_fac


def _compute_bucket_counts(records: list[dict[str, Any]]) -> dict[str, Any]:
    approved_2p: set[int] = set()
    approved_3p: set[int] = set()
    approved_4p: set[int] = set()
    approved_all: set[int] = set()
    approved_students: set[int] = set()
    pending_ids: set[int] = set()
    rejected_ids: set[int] = set()
    final_ids: set[int] = set()
    latest_final_at: str | None = None

    for r in records:
        tid = r["team_id"]
        raw_st = r["raw_approval_status"]
        if raw_st == "APPROVED":
            approved_all.add(tid)
            if r["team_size"] == 2:
                approved_2p.add(tid)
            elif r["team_size"] == 3:
                approved_3p.add(tid)
            elif r["team_size"] == 4:
                approved_4p.add(tid)
            for sid in r["member_student_ids"]:
                approved_students.add(sid)
            if r["is_final_accepted"]:
                final_ids.add(tid)
                fa = r["final_accepted_at"]
                if fa and (latest_final_at is None or fa > latest_final_at):
                    latest_final_at = fa
        elif raw_st == "PENDING":
            pending_ids.add(tid)
        elif raw_st == "REJECTED":
            rejected_ids.add(tid)

    is_finalized = len(final_ids) > 0 and len(final_ids) == len(approved_all) and len(pending_ids) == 0
    awaiting_final = len(approved_all - final_ids)
    return {
        "approved_2p_teams": len(approved_2p),
        "approved_3p_teams": len(approved_3p),
        "approved_4p_teams": len(approved_4p),
        "total_approved_teams": len(approved_all),
        "total_approved_students": len(approved_students),
        "pending_teams": len(pending_ids),
        "rejected_teams": len(rejected_ids),
        "final_accepted_teams": len(final_ids),
        "awaiting_final_acceptance_teams": awaiting_final,
        "final_acceptance_status": (
            "FINAL ACCEPTED"
            if is_finalized
            else ("PARTIALLY FINALIZED" if len(final_ids) > 0 else "OPEN")
        ),
        "final_accepted_at": latest_final_at,
    }


def _compute_team_request_coverage(db: Session) -> dict[str, dict[str, Any]]:
    """Compute distinct registered-team request coverage without loading student rows."""
    from sqlalchemy import select

    team_rows = db.execute(
        select(
            Team.id,
            Team.team_number,
            Team.team_size,
            Team.approval_status,
            Team.is_final_accepted,
        )
    ).all()
    alloc_rows = db.execute(
        select(FacultyTeamAllocation.team_id, FacultyTeamAllocation.faculty_id)
    ).all()
    hist_team_ids = {
        int(r[0])
        for r in db.execute(select(FacultySelectionHistory.team_id).distinct()).all()
    }
    alloc_map = {int(r[0]): int(r[1]) for r in alloc_rows}

    def _empty(label: str) -> dict[str, Any]:
        return {
            "academic_year": label,
            "total_registered_teams": 0,
            "requests_submitted_teams": 0,
            "requests_not_submitted_teams": 0,
            "active_request_teams": 0,
            "needs_reselection_teams": 0,
            "approved_2p_teams": 0,
            "approved_3p_teams": 0,
            "approved_4p_teams": 0,
            "total_approved_teams": 0,
            "pending_teams": 0,
            "rejected_teams": 0,
            "final_accepted_teams": 0,
            "awaiting_final_acceptance_teams": 0,
            "request_submission_pct": 0.0,
            "approval_pct": 0.0,
        }

    buckets = {
        "all_years": _empty("All Years"),
        "second_year": _empty(SECOND_YEAR),
        "third_year": _empty(THIRD_YEAR),
    }

    for tid, team_no, team_size, raw_status, is_final in team_rows:
        tid = int(tid)
        sz = int(team_size or 0)
        st = (raw_status or "PENDING").strip().upper()
        fin = bool(is_final) and st == "APPROVED"
        yr_label, is_known, _ = resolve_team_academic_year(team_no)
        target_keys = ["all_years"]
        if is_known and yr_label == SECOND_YEAR:
            target_keys.append("second_year")
        elif is_known and yr_label == THIRD_YEAR:
            target_keys.append("third_year")

        in_alloc = tid in alloc_map
        in_hist = tid in hist_team_ids
        ever_submitted = in_alloc or in_hist
        is_active_req = in_alloc and st in ("PENDING", "APPROVED")

        for k in target_keys:
            b = buckets[k]
            b["total_registered_teams"] += 1
            if ever_submitted:
                b["requests_submitted_teams"] += 1
                if is_active_req:
                    b["active_request_teams"] += 1
                else:
                    b["needs_reselection_teams"] += 1
            else:
                b["requests_not_submitted_teams"] += 1

            if in_alloc:
                if st == "APPROVED":
                    b["total_approved_teams"] += 1
                    if sz == 2:
                        b["approved_2p_teams"] += 1
                    elif sz == 3:
                        b["approved_3p_teams"] += 1
                    elif sz == 4:
                        b["approved_4p_teams"] += 1
                    if fin:
                        b["final_accepted_teams"] += 1
                    else:
                        b["awaiting_final_acceptance_teams"] += 1
                elif st == "PENDING":
                    b["pending_teams"] += 1
                elif st == "REJECTED":
                    b["rejected_teams"] += 1

    for b in buckets.values():
        tot = b["total_registered_teams"]
        b["request_submission_pct"] = round((b["requests_submitted_teams"] / tot) * 100, 1) if tot else 0.0
        b["approval_pct"] = round((b["total_approved_teams"] / tot) * 100, 1) if tot else 0.0

    return buckets


def get_faculty_approval_coverage_teams(
    db: Session,
    *,
    bucket: str = "all",
    academic_year: str | None = None,
    search: str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    """Return read-only paginated team lists for any clickable summary card bucket."""
    year_filter = _normalize_year_filter(academic_year)
    bucket_norm = (bucket or "all").strip().lower()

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
    hist_rows = (
        db.query(FacultySelectionHistory)
        .options(joinedload(FacultySelectionHistory.faculty))
        .order_by(FacultySelectionHistory.created_at.desc(), FacultySelectionHistory.id.desc())
        .all()
    )
    latest_hist_by_team: dict[int, FacultySelectionHistory] = {}
    for h in hist_rows:
        latest_hist_by_team.setdefault(h.team_id, h)

    items: list[dict[str, Any]] = []
    q = (search or "").strip().lower()

    for team in teams:
        yr = _resolve_year(team)
        if year_filter and yr != year_filter:
            continue
        alloc = team.faculty_allocation
        latest_hist = latest_hist_by_team.get(team.id)
        in_alloc = alloc is not None and alloc.faculty is not None
        ever_submitted = in_alloc or (latest_hist is not None)
        raw_st = (team.approval_status or "PENDING").strip().upper() if in_alloc else "NOT ALLOCATED"
        is_final = bool(team.is_final_accepted) and raw_st == "APPROVED"
        is_active_req = in_alloc and raw_st in ("PENDING", "APPROVED")
        needs_reselection = ever_submitted and not is_active_req
        sz = int(team.team_size or 0)

        if bucket_norm in ("submitted", "requests_submitted"):
            if not ever_submitted:
                continue
        elif bucket_norm in ("never_submitted", "requests_not_submitted"):
            if ever_submitted:
                continue
        elif bucket_norm in ("active_request", "active"):
            if not is_active_req:
                continue
        elif bucket_norm in ("needs_reselection", "reselection"):
            if not needs_reselection:
                continue
        elif bucket_norm == "approved":
            if raw_st != "APPROVED":
                continue
        elif bucket_norm == "approved_2p":
            if raw_st != "APPROVED" or sz != 2:
                continue
        elif bucket_norm == "approved_3p":
            if raw_st != "APPROVED" or sz != 3:
                continue
        elif bucket_norm == "approved_4p":
            if raw_st != "APPROVED" or sz != 4:
                continue
        elif bucket_norm == "pending":
            if raw_st != "PENDING":
                continue
        elif bucket_norm == "rejected":
            if raw_st != "REJECTED":
                continue
        elif bucket_norm == "final_accepted":
            if not is_final:
                continue
        elif bucket_norm == "awaiting_final_acceptance":
            if raw_st != "APPROVED" or is_final:
                continue

        members_sorted = sorted(team.members or [], key=lambda m: m.member_order)
        leader = next(
            (
                m
                for m in members_sorted
                if (team.leader_student_id is not None and m.student_id == team.leader_student_id)
                or m.is_leader
            ),
            members_sorted[0] if members_sorted else None,
        )
        fac_name = (
            alloc.faculty.name
            if in_alloc
            else (latest_hist.faculty.name if latest_hist and latest_hist.faculty else None)
        )
        if q:
            hay = " ".join(
                [
                    team.team_number,
                    leader.student_name if leader else "",
                    leader.registration_number if leader else "",
                    fac_name or "",
                    *[m.student_name for m in members_sorted],
                    *[m.registration_number for m in members_sorted],
                ]
            ).lower()
            if q not in hay:
                continue

        if not ever_submitted:
            request_status = "NEVER SUBMITTED"
        elif needs_reselection:
            request_status = "NEEDS RESELECTION"
        else:
            request_status = "ACTIVE REQUEST"

        submitted_at = (
            alloc.allocated_at
            if in_alloc
            else (latest_hist.created_at if latest_hist else None)
        )
        items.append(
            {
                "team_id": team.id,
                "team_number": team.team_number,
                "academic_year": yr,
                "team_size": sz,
                "leader_name": leader.student_name if leader else "",
                "leader_registration_number": leader.registration_number if leader else "",
                "members": [
                    {
                        "student_name": m.student_name,
                        "registration_number": m.registration_number,
                        "section": m.section,
                        "is_leader": bool(m.is_leader),
                    }
                    for m in members_sorted
                ],
                "faculty_name": fac_name,
                "request_status": request_status,
                "approval_status": _map_status(raw_st, is_final) if in_alloc else (
                    "REJECTED" if (latest_hist and (latest_hist.approval_status or "").upper() == "REJECTED") else "NOT ALLOCATED"
                ),
                "final_acceptance_status": "FINAL ACCEPTED" if is_final else (
                    "AWAITING FINAL ACCEPTANCE" if raw_st == "APPROVED" else "NOT FINALIZED"
                ),
                "request_submitted_at": _format_dt(submitted_at),
                "rejection_reason": (
                    team.rejection_reason
                    if in_alloc and raw_st == "REJECTED"
                    else (latest_hist.rejection_reason if latest_hist and needs_reselection else None)
                ),
            }
        )

    safe_page = max(1, int(page))
    safe_size = max(1, min(200, int(page_size)))
    total = len(items)
    total_pages = max(1, ceil(total / safe_size))
    start = (safe_page - 1) * safe_size
    return {
        "bucket": bucket_norm,
        "academic_year": year_filter or "All Years",
        "total": total,
        "page": safe_page,
        "page_size": safe_size,
        "total_pages": total_pages,
        "items": items[start : start + safe_size],
    }


def _build_global_summary(
    faculties: list[Faculty],
    filtered_by_fac: dict[int, list[dict[str, Any]]],
    year_label: str | None,
) -> dict[str, Any]:
    all_records = [r for recs in filtered_by_fac.values() for r in recs]
    totals = _compute_bucket_counts(all_records)

    with_approved = 0
    for f in faculties:
        if any(r["raw_approval_status"] == "APPROVED" for r in filtered_by_fac.get(f.id, [])):
            with_approved += 1

    return {
        "academic_year": year_label or "All Years",
        "total_faculty": len(faculties),
        "faculty_with_approved_teams": with_approved,
        "faculty_without_approved_teams": max(0, len(faculties) - with_approved),
        **totals,
    }


def get_faculty_approval_report_summary(
    db: Session,
    *,
    academic_year: str | None = None,
    faculty_id: int | None = None,
    team_size: int | None = None,
    approval_status: str | None = None,
    final_acceptance_status: str | None = None,
    search: str | None = None,
) -> dict[str, Any]:
    year_filter = _normalize_year_filter(academic_year)
    faculties, records_by_fac = _load_report_dataset(db, faculty_id=faculty_id)

    filtered_by_fac: dict[int, list[dict[str, Any]]] = {}
    second_year_by_fac: dict[int, list[dict[str, Any]]] = {}
    third_year_by_fac: dict[int, list[dict[str, Any]]] = {}
    rows: list[dict[str, Any]] = []

    for fac in faculties:
        all_fac_recs = records_by_fac.get(fac.id, [])
        fac_filtered = [
            r
            for r in all_fac_recs
            if _matches_filters(
                r,
                year_filter=year_filter,
                team_size=team_size,
                approval_status=approval_status,
                final_acceptance_status=final_acceptance_status,
                search=search,
            )
        ]
        fac_sy = [
            r
            for r in all_fac_recs
            if _matches_filters(
                r,
                year_filter=SECOND_YEAR,
                team_size=team_size,
                approval_status=approval_status,
                final_acceptance_status=final_acceptance_status,
                search=search,
            )
        ]
        fac_ty = [
            r
            for r in all_fac_recs
            if _matches_filters(
                r,
                year_filter=THIRD_YEAR,
                team_size=team_size,
                approval_status=approval_status,
                final_acceptance_status=final_acceptance_status,
                search=search,
            )
        ]
        filtered_by_fac[fac.id] = fac_filtered
        second_year_by_fac[fac.id] = fac_sy
        third_year_by_fac[fac.id] = fac_ty

        # When search/status filter is active, hide non-matching faculties cleanly.
        has_active_narrowing = bool(
            (search and search.strip())
            or (approval_status and approval_status.strip().upper() not in ("", "ALL"))
            or (final_acceptance_status and final_acceptance_status.strip().upper() not in ("", "ALL"))
        )
        if has_active_narrowing and not fac_filtered:
            continue

        combined_counts = _compute_bucket_counts(fac_filtered)
        sy_counts = _compute_bucket_counts(fac_sy)
        ty_counts = _compute_bucket_counts(fac_ty)

        rows.append(
            {
                "faculty_id": fac.id,
                "faculty_code": fac.faculty_code,
                "original_serial_number": fac.original_serial_number,
                "faculty_name": fac.name,
                "designation": fac.designation or "Faculty",
                "department": fac.department,
                "academic_year": year_filter or "All Years",
                **combined_counts,
                "second_year": sy_counts,
                "third_year": ty_counts,
            }
        )

    coverage_buckets = _compute_team_request_coverage(db)
    active_cov = (
        coverage_buckets["second_year"]
        if year_filter == SECOND_YEAR
        else (
            coverage_buckets["third_year"]
            if year_filter == THIRD_YEAR
            else coverage_buckets["all_years"]
        )
    )
    return {
        "filters": {
            "academic_year": year_filter or "All Years",
            "faculty_id": faculty_id,
            "team_size": team_size,
            "approval_status": approval_status or "ALL",
            "final_acceptance_status": final_acceptance_status or "ALL",
            "search": (search or "").strip(),
        },
        "request_coverage": {
            **coverage_buckets,
            "active": active_cov,
        },
        "summary": _build_global_summary(faculties, filtered_by_fac, year_filter),
        "second_year_summary": _build_global_summary(faculties, second_year_by_fac, SECOND_YEAR),
        "third_year_summary": _build_global_summary(faculties, third_year_by_fac, THIRD_YEAR),
        "rows": rows,
        "faculty_options": [
            {"id": f.id, "name": f.name, "faculty_code": f.faculty_code} for f in faculties
        ],
    }


def get_faculty_approval_report_detail(
    db: Session,
    faculty_id: int,
    *,
    academic_year: str | None = None,
    team_size: int | None = None,
    approval_status: str | None = None,
    final_acceptance_status: str | None = None,
    search: str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    year_filter = _normalize_year_filter(academic_year)
    faculties, records_by_fac = _load_report_dataset(db, faculty_id=faculty_id)
    fac = faculties[0]
    all_recs = records_by_fac.get(fac.id, [])
    filtered = [
        r
        for r in all_recs
        if _matches_filters(
            r,
            year_filter=year_filter,
            team_size=team_size,
            approval_status=approval_status,
            final_acceptance_status=final_acceptance_status,
            search=search,
        )
    ]
    filtered.sort(key=lambda r: (r["academic_year"], r["team_number"]))

    approved_2p = [r for r in filtered if r["raw_approval_status"] == "APPROVED" and r["team_size"] == 2]
    approved_3p = [r for r in filtered if r["raw_approval_status"] == "APPROVED" and r["team_size"] == 3]
    approved_4p = [r for r in filtered if r["raw_approval_status"] == "APPROVED" and r["team_size"] == 4]
    pending_teams = [r for r in filtered if r["raw_approval_status"] == "PENDING"]
    rejected_teams = [r for r in filtered if r["raw_approval_status"] == "REJECTED"]
    other_teams = [
        r
        for r in filtered
        if r["raw_approval_status"] not in ("APPROVED", "PENDING", "REJECTED")
    ]

    safe_page = max(1, int(page))
    safe_size = max(1, min(200, int(page_size)))
    total_teams = len(filtered)
    total_pages = max(1, ceil(total_teams / safe_size))
    start = (safe_page - 1) * safe_size
    paginated_items = filtered[start : start + safe_size]

    return {
        "faculty": {
            "id": fac.id,
            "faculty_code": fac.faculty_code,
            "name": fac.name,
            "designation": fac.designation or "Faculty",
            "department": fac.department,
            "email": fac.email,
        },
        "counts": _compute_bucket_counts(filtered),
        "second_year_counts": _compute_bucket_counts(
            [r for r in all_recs if r["academic_year"] == SECOND_YEAR]
        ),
        "third_year_counts": _compute_bucket_counts(
            [r for r in all_recs if r["academic_year"] == THIRD_YEAR]
        ),
        "approved_2p": approved_2p,
        "approved_3p": approved_3p,
        "approved_4p": approved_4p,
        "pending_teams": pending_teams,
        "rejected_teams": rejected_teams,
        "other_teams": other_teams,
        "pagination": {
            "page": safe_page,
            "page_size": safe_size,
            "total": total_teams,
            "total_pages": total_pages,
            "items": paginated_items,
        },
    }


def _write_sheet(wb: Workbook, title: str, headers: list[str], rows: list[list[Any]]) -> None:
    ws = wb.create_sheet(title=title[:31])
    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.border = CELL_BORDER
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[1].height = 26

    for r_idx, row_vals in enumerate(rows, start=2):
        fill = EVEN_ROW_FILL if r_idx % 2 == 0 else ODD_ROW_FILL
        for c_idx, val in enumerate(row_vals, start=1):
            cell = ws.cell(row=r_idx, column=c_idx, value=val)
            cell.fill = fill
            cell.font = BODY_FONT
            cell.border = CELL_BORDER
            cell.alignment = Alignment(vertical="center", wrap_text=True)

    for col_idx, header in enumerate(headers, start=1):
        max_len = len(str(header))
        for r_vals in rows[:200]:
            if col_idx - 1 < len(r_vals):
                max_len = max(max_len, min(48, len(str(r_vals[col_idx - 1] or ""))))
        ws.column_dimensions[get_column_letter(col_idx)].width = max(12, min(50, max_len + 4))
    ws.freeze_panes = "A2"


def _team_rows_for_excel(records: list[dict[str, Any]]) -> list[list[Any]]:
    out: list[list[Any]] = []
    for idx, r in enumerate(sorted(records, key=lambda x: (x["faculty_name"], x["academic_year"], x["team_number"])), start=1):
        member_text = "; ".join(
            f"{m['student_name']} ({m['registration_number']})" for m in r["members"]
        )
        out.append(
            [
                idx,
                r["faculty_name"],
                r["team_number"],
                r["academic_year"],
                f"{r['team_size']}P",
                r["leader_name"],
                r["leader_registration_number"],
                member_text,
                r["approval_status"],
                r["final_acceptance_status"],
                r["approved_at"][:19].replace("T", " ") + " UTC" if r["approved_at"] else "",
                r["final_accepted_at"][:19].replace("T", " ") + " UTC" if r["final_accepted_at"] else "",
                r["rejection_reason"] or "",
            ]
        )
    return out


def build_faculty_approval_report_excel(
    db: Session,
    *,
    academic_year: str | None = None,
    faculty_id: int | None = None,
    team_size: int | None = None,
    approval_status: str | None = None,
    final_acceptance_status: str | None = None,
    search: str | None = None,
) -> bytes:
    report = get_faculty_approval_report_summary(
        db,
        academic_year=academic_year,
        faculty_id=faculty_id,
        team_size=team_size,
        approval_status=approval_status,
        final_acceptance_status=final_acceptance_status,
        search=search,
    )
    year_filter = _normalize_year_filter(academic_year)
    _facs, records_by_fac = _load_report_dataset(db, faculty_id=faculty_id)
    all_filtered = [
        r
        for recs in records_by_fac.values()
        for r in recs
        if _matches_filters(
            r,
            year_filter=year_filter,
            team_size=team_size,
            approval_status=approval_status,
            final_acceptance_status=final_acceptance_status,
            search=search,
        )
    ]

    wb = Workbook()
    # Remove default sheet after creating ours
    default_ws = wb.active

    summary_headers = [
        "S.No",
        "Faculty Code",
        "Faculty Name",
        "Designation",
        "Academic Year",
        "Approved 2P",
        "Approved 3P",
        "Approved 4P",
        "Total Approved Teams",
        "Total Approved Students",
        "Pending Teams",
        "Rejected Teams",
        "Final Accepted Teams",
        "Final Acceptance Status",
        "25CSE Approved Teams",
        "25CSE Approved Students",
        "25CSE Final Status",
        "24CSE Approved Teams",
        "24CSE Approved Students",
        "24CSE Final Status",
    ]
    summary_rows = [
        [
            idx,
            row["faculty_code"],
            row["faculty_name"],
            row["designation"],
            row["academic_year"],
            row["approved_2p_teams"],
            row["approved_3p_teams"],
            row["approved_4p_teams"],
            row["total_approved_teams"],
            row["total_approved_students"],
            row["pending_teams"],
            row["rejected_teams"],
            row["final_accepted_teams"],
            row["final_acceptance_status"],
            row["second_year"]["total_approved_teams"],
            row["second_year"]["total_approved_students"],
            row["second_year"]["final_acceptance_status"],
            row["third_year"]["total_approved_teams"],
            row["third_year"]["total_approved_students"],
            row["third_year"]["final_acceptance_status"],
        ]
        for idx, row in enumerate(report["rows"], start=1)
    ]
    _write_sheet(wb, "Faculty Approval Summary", summary_headers, summary_rows)

    team_headers = [
        "S.No",
        "Faculty Name",
        "Team ID",
        "Academic Year",
        "Team Size",
        "Team Leader",
        "Leader Reg No",
        "Team Members",
        "Approval Status",
        "Final Acceptance Status",
        "Approved At",
        "Final Accepted At",
        "Rejection Reason",
    ]
    approved_all = [r for r in all_filtered if r["raw_approval_status"] == "APPROVED"]
    _write_sheet(
        wb,
        "Second Year Approved Teams",
        team_headers,
        _team_rows_for_excel([r for r in approved_all if r["academic_year"] == SECOND_YEAR]),
    )
    _write_sheet(
        wb,
        "Third Year Approved Teams",
        team_headers,
        _team_rows_for_excel([r for r in approved_all if r["academic_year"] == THIRD_YEAR]),
    )
    _write_sheet(
        wb,
        "Approved 2P Teams",
        team_headers,
        _team_rows_for_excel([r for r in approved_all if r["team_size"] == 2]),
    )
    _write_sheet(
        wb,
        "Approved 3P Teams",
        team_headers,
        _team_rows_for_excel([r for r in approved_all if r["team_size"] == 3]),
    )
    _write_sheet(
        wb,
        "Approved 4P Teams",
        team_headers,
        _team_rows_for_excel([r for r in approved_all if r["team_size"] == 4]),
    )
    _write_sheet(
        wb,
        "Pending Teams",
        team_headers,
        _team_rows_for_excel([r for r in all_filtered if r["raw_approval_status"] == "PENDING"]),
    )
    _write_sheet(
        wb,
        "Rejected Teams",
        team_headers,
        _team_rows_for_excel([r for r in all_filtered if r["raw_approval_status"] == "REJECTED"]),
    )
    _write_sheet(
        wb,
        "Final Accepted Teams",
        team_headers,
        _team_rows_for_excel([r for r in approved_all if r["is_final_accepted"]]),
    )

    wb.remove(default_ws)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
