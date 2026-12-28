from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from math import ceil
import re

from fastapi import HTTPException, status
from sqlalchemy import case, delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.cache import cache_delete, cache_get_or_set_json
from app.config import get_settings
from app.models import (
    Admin,
    AllocationHistory,
    Faculty,
    FacultyAccount,
    FacultyAuditLog,
    FacultySelectionHistory,
    FacultySubjectAllocation,
    FacultyTeamAllocation,
    PortalAuditLog,
    ProjectTitleSubmission,
    Student,
    Team,
    TeamEvaluation,
    TeamMember,
)
from app.schemas import (
    AllocationHistoryItem,
    FacultyAccountCreateRequest,
    FacultyAccountEmailUpdateRequest,
    FacultyAccountItem,
    FacultyAccountPasswordUpdateRequest,
    FacultyAccountProvisionAllResponse,
    FacultyMeetingVerifyRequest,
    FacultyMeetingVerifyResponse,
    FacultySelectionHistoryItem,
    FacultyAccountResetResponse,
    FacultyAllocatedTeamItem,
    FacultyClearAssignedTeamsRequest,
    FacultyClearAssignedTeamsResponse,
    FacultyCreateRequest,
    FacultyDashboardOverview,
    FacultyDetailResponse,
    FacultyGuideOptionItem,
    FacultyGuideSelectionInfo,
    FacultyPortalDashboardResponse,
    FacultySubjectItem,
    FacultySummaryItem,
    FacultyTeamAssignRequest,
    FacultyTeamCountsUpdateRequest,
    FacultyTeamReassignRequest,
    FacultyUpdateRequest,
    StudentFacultyGuideSelectResponse,
    StudentFacultyGuideStatusResponse,
    TeamApprovalDecisionResponse,
    TeamEvaluationItem,
    TeamEvaluationUpdateRequest,
    TeamMemberResponse,
)
from app.security import hash_secret
from app.services.faculty_import_service import detect_missing_serial_numbers
from app.services.server_management_service import (
    ensure_faculty_selection_available,
    get_portal_availability,
)
from app.services.team_service import get_student_team, serialize_team
from app.services.validation import format_cgpa_display, resolve_team_academic_year


def _invalidate_faculty_caches() -> None:
    cache_delete("admin:stats:v2", "faculty:dashboard:v1", "faculty:guide_roster:v1")


def _compute_faculty_counts_map(
    db: Session, faculty_ids: list[int] | None = None
) -> dict[int, tuple[int, int, int]]:
    """Aggregate (2P, 3P, 4P) team counts directly from FacultyTeamAllocation JOIN Team."""
    stmt = (
        select(
            FacultyTeamAllocation.faculty_id,
            func.coalesce(func.sum(case((Team.team_size == 2, 1), else_=0)), 0),
            func.coalesce(func.sum(case((Team.team_size == 3, 1), else_=0)), 0),
            func.coalesce(func.sum(case((Team.team_size == 4, 1), else_=0)), 0),
        )
        .join(Team, Team.id == FacultyTeamAllocation.team_id)
        .group_by(FacultyTeamAllocation.faculty_id)
    )
    if faculty_ids:
        stmt = stmt.where(FacultyTeamAllocation.faculty_id.in_(faculty_ids))
    rows = db.execute(stmt).all()
    return {
        int(fid): (int(c2 or 0), int(c3 or 0), int(c4 or 0))
        for fid, c2, c3, c4 in rows
    }


def _resolve_academic_year_label(student: Student | None, team: Team | None = None) -> str:
    if team is not None:
        team_year, is_known, _ = resolve_team_academic_year(team.team_number)
        if is_known:
            return "II Year" if team_year == "Second Year" else "III Year"
    if student is not None:
        if (student.year or "").strip() == "II Year" or (student.semester or "").strip() == "II-II":
            return "II Year"
        if (student.year or "").strip() == "III Year" or (student.semester or "").strip() == "III-II":
            return "III Year"
    if team is not None and team.leader is not None:
        ldr = team.leader
        if (ldr.year or "").strip() == "II Year" or (ldr.semester or "").strip() == "II-II":
            return "II Year"
    return "III Year"


def _compute_faculty_year_student_counts(
    db: Session, academic_year: str
) -> dict[int, int]:
    """Sum Team.team_size per faculty_id strictly for the given academic_year ('II Year' or 'III Year')."""
    if academic_year == "II Year":
        year_filter = (Student.year == "II Year") | (Student.semester == "II-II")
    else:
        year_filter = (
            (Student.year == "III Year")
            | (Student.semester == "III-II")
            | ((Student.year.is_(None)) & (Student.semester.is_(None)))
        )

    rows = db.execute(
        select(
            FacultyTeamAllocation.faculty_id,
            func.coalesce(func.sum(Team.team_size), 0),
        )
        .join(Team, Team.id == FacultyTeamAllocation.team_id)
        .join(Student, Student.id == Team.leader_student_id)
        .where(year_filter)
        .group_by(FacultyTeamAllocation.faculty_id)
    ).all()
    return {int(fid): int(total or 0) for fid, total in rows}


def _serialize_faculty_summary(
    fac: Faculty, counts: tuple[int, int, int] = (0, 0, 0)
) -> FacultySummaryItem:
    c2_alloc, c3_alloc, c4_alloc = counts
    allocated_teams = c2_alloc + c3_alloc + c4_alloc
    c2 = fac.two_p_teams_count if fac.two_p_teams_count is not None else c2_alloc
    c3 = fac.three_p_teams_count if fac.three_p_teams_count is not None else c3_alloc
    c4 = fac.four_p_teams_count if fac.four_p_teams_count is not None else c4_alloc
    total_teams = c2 + c3 + c4
    total_students = (2 * c2) + (3 * c3) + (4 * c4)
    max_teams = int(fac.max_teams if fac.max_teams is not None else 4)
    remaining_slots = max(0, max_teams - allocated_teams)
    return FacultySummaryItem(
        id=fac.id,
        faculty_code=fac.faculty_code,
        original_serial_number=fac.original_serial_number,
        name=fac.name,
        department=fac.department,
        designation=fac.designation,
        subjects_assigned=fac.subjects_assigned,
        year=fac.year,
        semester=fac.semester,
        section=fac.section,
        admin_responsibilities=fac.admin_responsibilities,
        email=fac.email,
        mobile=fac.mobile,
        status=fac.status,
        two_p_teams=c2,
        three_p_teams=c3,
        four_p_teams=c4,
        total_teams=total_teams,
        total_students=total_students,
        max_teams=max_teams,
        allocated_teams=allocated_teams,
        remaining_slots=remaining_slots,
        ii_year_capacity=fac.ii_year_capacity,
        iii_year_capacity=fac.iii_year_capacity,
        is_eligible_for_selection=bool(getattr(fac, "is_eligible_for_selection", True)),
        assisting_faculty_note=getattr(fac, "assisting_faculty_note", None),
        subjects=[
            FacultySubjectItem(
                id=s.id,
                subject_order=s.subject_order,
                subject_name=s.subject_name,
                year=s.year,
                semester=s.semester,
                section=s.section,
            )
            for s in sorted(fac.subject_allocations or [], key=lambda x: x.subject_order)
        ],
        created_at=fac.created_at,
        updated_at=fac.updated_at,
    )


def list_faculties(
    db: Session,
    *,
    search: str | None = None,
    status_filter: str | None = None,
    has_teams: str | None = None,
    sort_by: str = "serial",
    sort_dir: str = "asc",
    page: int | None = None,
    page_size: int = 25,
) -> dict | list[FacultySummaryItem]:
    query = db.query(Faculty).options(selectinload(Faculty.subject_allocations))

    if search and search.strip():
        term = f"%{search.strip()}%"
        query = query.filter(
            (Faculty.name.ilike(term))
            | (Faculty.faculty_code.ilike(term))
            | (Faculty.subjects_assigned.ilike(term))
            | (Faculty.section.ilike(term))
        )
    if status_filter and status_filter.strip() in ("Active", "Inactive"):
        query = query.filter(Faculty.status == status_filter.strip())

    all_faculties = query.order_by(Faculty.original_serial_number.asc()).all()
    counts_map = _compute_faculty_counts_map(db, [f.id for f in all_faculties])
    items = [
        _serialize_faculty_summary(f, counts_map.get(f.id, (0, 0, 0)))
        for f in all_faculties
    ]

    if has_teams == "with_teams":
        items = [i for i in items if i.total_teams > 0]
    elif has_teams == "without_teams":
        items = [i for i in items if i.total_teams == 0]

    reverse = sort_dir.lower() == "desc"
    if sort_by == "total_teams":
        items.sort(key=lambda i: (i.total_teams, -i.original_serial_number), reverse=reverse)
    elif sort_by == "total_students":
        items.sort(key=lambda i: (i.total_students, -i.original_serial_number), reverse=reverse)
    elif sort_by == "name":
        items.sort(key=lambda i: i.name.casefold(), reverse=reverse)
    else:
        items.sort(key=lambda i: i.original_serial_number, reverse=reverse)

    if page is None:
        return items

    total = len(items)
    total_pages = max(1, ceil(total / page_size))
    start = (page - 1) * page_size
    return {
        "items": items[start : start + page_size],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


def get_faculty_details(
    db: Session, faculty_id: int, *, team_size: int | None = None
) -> FacultyDetailResponse:
    fac = (
        db.query(Faculty)
        .options(joinedload(Faculty.subject_allocations))
        .filter(Faculty.id == faculty_id)
        .first()
    )
    if fac is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Faculty not found.")

    counts = _compute_faculty_counts_map(db, [fac.id]).get(fac.id, (0, 0, 0))
    summary = _serialize_faculty_summary(fac, counts)

    alloc_query = (
        db.query(FacultyTeamAllocation)
        .options(
            joinedload(FacultyTeamAllocation.team)
            .joinedload(Team.members)
            .joinedload(TeamMember.student),
            joinedload(FacultyTeamAllocation.team)
            .joinedload(Team.title_submissions)
            .joinedload(ProjectTitleSubmission.reviewed_by_faculty),
        )
        .filter(FacultyTeamAllocation.faculty_id == fac.id)
    )
    if team_size in (2, 3, 4):
        alloc_query = alloc_query.join(Team).filter(Team.team_size == team_size)

    allocs = alloc_query.order_by(FacultyTeamAllocation.allocated_at.desc()).all()

    assigned_teams: list[FacultyAllocatedTeamItem] = []
    for alloc in allocs:
        team = alloc.team
        if team is None:
            continue
        members_sorted = sorted(team.members, key=lambda m: m.member_order)
        leader = next((m for m in members_sorted if m.is_leader), members_sorted[0])
        assigned_teams.append(
            FacultyAllocatedTeamItem(
                allocation_id=alloc.id,
                team_id=team.id,
                team_number=team.team_number,
                team_size=team.team_size,
                group_name=team.group_name,
                academic_year=resolve_team_academic_year(team.team_number)[0],
                is_known_academic_year=resolve_team_academic_year(team.team_number)[1],
                academic_year_note=resolve_team_academic_year(team.team_number)[2],
                leader_name=leader.student_name,
                leader_registration_number=leader.registration_number,
                is_locked=team.is_locked,
                approval_status=getattr(team, "approval_status", "PENDING") or "PENDING",
                approved_at=getattr(team, "approved_at", None),
                rejected_at=getattr(team, "rejected_at", None),
                rejection_reason=getattr(team, "rejection_reason", None),
                allocated_by=alloc.allocated_by,
                allocated_at=alloc.allocated_at,
                submitted_at=team.submitted_at,
                meeting_confirmed_by_student=bool(
                    getattr(team, "meeting_confirmed_by_student", False)
                ),
                meeting_confirmed_at=getattr(team, "meeting_confirmed_at", None),
                faculty_meeting_status=(
                    getattr(team, "faculty_meeting_status", None) or "AWAITING_VERIFICATION"
                ),
                faculty_meeting_remarks=getattr(team, "faculty_meeting_remarks", None),
                faculty_meeting_date=getattr(team, "faculty_meeting_date", None),
                next_meeting_date=getattr(team, "next_meeting_date", None),
                faculty_meeting_verified_at=getattr(
                    team, "faculty_meeting_verified_at", None
                ),
                project_title=__import__(
                    "app.services.project_title_service",
                    fromlist=["build_project_title_summary"],
                ).build_project_title_summary(
                    getattr(team, "title_submissions", None),
                    current_allocation_version=int(getattr(team, "allocation_version", 1) or 1),
                ),
                members=[
                    TeamMemberResponse(
                        id=m.id,
                        member_order=m.member_order,
                        is_leader=m.is_leader,
                        student_name=m.student_name,
                        registration_number=m.registration_number,
                        gender=m.gender,
                        mobile_number=m.mobile_number,
                        email=m.email,
                        cgpa=float(m.cgpa) if m.cgpa is not None else None,
                        cgpa_display=format_cgpa_display(m.cgpa),
                        branch=(
                            m.student.branch
                            if getattr(m, "student", None) and m.student.branch
                            else "CSE"
                        ),
                        year=(
                            m.student.year
                            if getattr(m, "student", None) and m.student.year
                            else "III Year"
                        ),
                        section=m.section,
                        group_name=m.group_name,
                        github_url=m.github_url,
                        linkedin_url=m.linkedin_url,
                    )
                    for m in members_sorted
                ],
            )
        )

    return FacultyDetailResponse(
        **summary.model_dump(),
        assigned_teams=assigned_teams,
    )


def create_faculty(
    db: Session, payload: FacultyCreateRequest, admin: Admin
) -> FacultySummaryItem:
    dup_name = (
        db.query(Faculty)
        .filter(func.lower(Faculty.name) == payload.name.lower())
        .first()
    )
    if dup_name is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Faculty '{payload.name}' already exists.",
        )

    max_serial = db.query(func.coalesce(func.max(Faculty.original_serial_number), 0)).scalar() or 0
    serial = payload.original_serial_number or (int(max_serial) + 1)

    if (
        db.query(Faculty)
        .filter(Faculty.original_serial_number == serial)
        .first()
        is not None
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Serial number {serial} is already assigned to another faculty member.",
        )

    if payload.faculty_code:
        if (
            db.query(Faculty)
            .filter(func.lower(Faculty.faculty_code) == payload.faculty_code.lower())
            .first()
            is not None
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Faculty ID '{payload.faculty_code}' is already assigned to another faculty member.",
            )
        faculty_code = payload.faculty_code
    else:
        seq = serial
        faculty_code = f"FAC{seq:03d}"
        while (
            db.query(Faculty)
            .filter(func.lower(Faculty.faculty_code) == faculty_code.lower())
            .first()
            is not None
        ):
            seq += 1
            faculty_code = f"FAC{seq:03d}"

    if payload.email:
        if (
            db.query(Faculty)
            .filter(func.lower(Faculty.email) == payload.email.lower())
            .first()
            is not None
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Email '{payload.email}' is already registered for another faculty member.",
            )

    subjects_list = payload.subjects or []
    subjects_summary = payload.subjects_assigned or (
        " | ".join(s.subject_name for s in subjects_list if s.subject_name.strip())
        or None
    )

    fac = Faculty(
        faculty_code=faculty_code,
        original_serial_number=serial,
        name=payload.name,
        department=payload.department,
        designation=payload.designation,
        subjects_assigned=subjects_summary,
        year=payload.year,
        semester=payload.semester,
        section=payload.section,
        admin_responsibilities=payload.admin_responsibilities,
        email=payload.email,
        mobile=payload.mobile,
        status=payload.status,
        max_teams=payload.max_teams,
    )
    db.add(fac)
    try:
        db.flush()
        for item in subjects_list:
            if item.subject_name.strip():
                db.add(
                    FacultySubjectAllocation(
                        faculty_id=fac.id,
                        subject_order=item.subject_order,
                        subject_name=item.subject_name.strip(),
                        year=item.year or payload.year,
                        semester=item.semester or payload.semester,
                        section=item.section or payload.section,
                    )
                )
        db.add(
            FacultyAuditLog(
                admin_id=admin.id,
                admin_username=admin.username,
                faculty_id=fac.id,
                action="CREATE",
                details=f"Created faculty {fac.faculty_code} ({fac.name}, S.No {fac.original_serial_number}).",
            )
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Duplicate faculty email, mobile, code, or serial number.",
        ) from exc

    _invalidate_faculty_caches()
    db.refresh(fac)
    return _serialize_faculty_summary(fac)


def update_faculty(
    db: Session, faculty_id: int, payload: FacultyUpdateRequest, admin: Admin
) -> FacultySummaryItem:
    fac = (
        db.query(Faculty)
        .options(joinedload(Faculty.subject_allocations))
        .filter(Faculty.id == faculty_id)
        .first()
    )
    if fac is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Faculty not found.")

    if payload.name is not None and payload.name.lower() != fac.name.lower():
        if (
            db.query(Faculty)
            .filter(func.lower(Faculty.name) == payload.name.lower(), Faculty.id != fac.id)
            .first()
            is not None
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Another faculty record already uses name '{payload.name}'.",
            )
        fac.name = payload.name

    for attr in (
        "department",
        "designation",
        "subjects_assigned",
        "year",
        "semester",
        "section",
        "admin_responsibilities",
        "email",
        "mobile",
    ):
        val = getattr(payload, attr)
        if val is not None:
            setattr(fac, attr, val if val != "" else None)

    action_type = "UPDATE"
    if payload.status is not None and payload.status != fac.status:
        action_type = "DEACTIVATE" if payload.status == "Inactive" else "ACTIVATE"
        fac.status = payload.status
    if payload.two_p_teams is not None:
        fac.two_p_teams_count = int(payload.two_p_teams)
    if payload.three_p_teams is not None:
        fac.three_p_teams_count = int(payload.three_p_teams)
    if payload.four_p_teams is not None:
        fac.four_p_teams_count = int(payload.four_p_teams)
    if payload.max_teams is not None:
        fac.max_teams = int(payload.max_teams)

    if payload.subjects is not None:
        db.execute(
            delete(FacultySubjectAllocation).where(
                FacultySubjectAllocation.faculty_id == fac.id
            )
        )
        for item in payload.subjects:
            if item.subject_name.strip():
                db.add(
                    FacultySubjectAllocation(
                        faculty_id=fac.id,
                        subject_order=item.subject_order,
                        subject_name=item.subject_name.strip(),
                        year=item.year or fac.year,
                        semester=item.semester or fac.semester,
                        section=item.section or fac.section,
                    )
                )
        if payload.subjects_assigned is None:
            fac.subjects_assigned = (
                " | ".join(s.subject_name.strip() for s in payload.subjects if s.subject_name.strip())
                or None
            )

    db.add(
        FacultyAuditLog(
            admin_id=admin.id,
            admin_username=admin.username,
            faculty_id=fac.id,
            action=action_type,
            details=f"{action_type} faculty {fac.faculty_code} ({fac.name}).",
        )
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Duplicate faculty email or mobile number.",
        ) from exc

    _invalidate_faculty_caches()
    db.refresh(fac)
    counts = _compute_faculty_counts_map(db, [fac.id]).get(fac.id, (0, 0, 0))
    return _serialize_faculty_summary(fac, counts)


def update_faculty_team_counts(
    db: Session,
    faculty_id: int,
    payload: FacultyTeamCountsUpdateRequest,
    admin: Admin,
) -> FacultySummaryItem:
    fac = (
        db.query(Faculty)
        .options(joinedload(Faculty.subject_allocations))
        .filter(Faculty.id == faculty_id)
        .first()
    )
    if fac is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Faculty not found."
        )

    fac.two_p_teams_count = int(payload.two_p_teams)
    fac.three_p_teams_count = int(payload.three_p_teams)
    fac.four_p_teams_count = int(payload.four_p_teams)
    if payload.max_teams is not None:
        fac.max_teams = int(payload.max_teams)

    total_teams = fac.two_p_teams_count + fac.three_p_teams_count + fac.four_p_teams_count
    total_students = (
        2 * fac.two_p_teams_count
        + 3 * fac.three_p_teams_count
        + 4 * fac.four_p_teams_count
    )

    db.add(
        FacultyAuditLog(
            admin_id=admin.id,
            admin_username=admin.username,
            faculty_id=fac.id,
            action="UPDATE",
            details=(
                f"Updated team counts for {fac.faculty_code} ({fac.name}): "
                f"10={fac.two_p_teams_count}, 11={fac.three_p_teams_count}, "
                f"12={fac.four_p_teams_count}, Teams={total_teams}, Students={total_students}."
            ),
        )
    )
    db.commit()
    _invalidate_faculty_caches()
    db.refresh(fac)
    counts = _compute_faculty_counts_map(db, [fac.id]).get(fac.id, (0, 0, 0))
    return _serialize_faculty_summary(fac, counts)


def reset_all_faculty_team_counts(db: Session, admin: Admin) -> dict:
    """Clear manual 10/11/12 team count overrides so all faculty counts revert to live allocated teams."""
    updated = db.query(Faculty).update(
        {
            Faculty.two_p_teams_count: None,
            Faculty.three_p_teams_count: None,
            Faculty.four_p_teams_count: None,
        },
        synchronize_session=False,
    )
    db.add(
        FacultyAuditLog(
            admin_id=admin.id,
            admin_username=admin.username,
            faculty_id=None,
            action="UPDATE",
            details=f"Reset manual 10/11/12 team counts across {int(updated or 0)} faculty record(s).",
        )
    )
    db.commit()
    _invalidate_faculty_caches()
    return {
        "message": "Reset all editable team counts successfully.",
        "updated_faculty": int(updated or 0),
    }


def deactivate_or_delete_faculty(
    db: Session,
    faculty_id: int,
    admin: Admin,
    *,
    safe_deactivate: bool = False,
) -> dict:
    fac = db.query(Faculty).filter(Faculty.id == faculty_id).first()
    if fac is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Faculty not found.")

    active_alloc_count = (
        db.query(func.count(FacultyTeamAllocation.id))
        .filter(FacultyTeamAllocation.faculty_id == fac.id)
        .scalar()
        or 0
    )
    history_count = (
        db.query(func.count(AllocationHistory.id))
        .filter(
            or_(
                AllocationHistory.previous_faculty_id == fac.id,
                AllocationHistory.new_faculty_id == fac.id,
            )
        )
        .scalar()
        or 0
    )

    if active_alloc_count > 0 and not safe_deactivate:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Cannot delete {fac.name} because {active_alloc_count} team(s) are currently assigned. "
                "Deactivate this faculty record or reassign those teams first."
            ),
        )

    if active_alloc_count > 0 or history_count > 0:
        fac.status = "Inactive"
        db.add(
            FacultyAuditLog(
                admin_id=admin.id,
                admin_username=admin.username,
                faculty_id=fac.id,
                action="DEACTIVATE",
                details=(
                    f"Safely deactivated {fac.faculty_code} ({fac.name}) during removal "
                    f"(active_teams={active_alloc_count}, history_records={history_count})."
                ),
            )
        )
        db.commit()
        _invalidate_faculty_caches()
        return {
            "action": "deactivated",
            "id": fac.id,
            "status": "Inactive",
            "message": (
                f"Faculty {fac.name} has assigned teams or historical records, so it was marked "
                "Inactive instead of permanently deleted to preserve existing allocations."
            ),
        }

    fac_code = fac.faculty_code
    fac_name = fac.name
    db.delete(fac)
    db.flush()
    db.add(
        FacultyAuditLog(
            admin_id=admin.id,
            admin_username=admin.username,
            faculty_id=None,
            action="DEACTIVATE",
            details=f"Removed unassigned faculty {fac_code} ({fac_name}).",
        )
    )
    db.commit()
    _invalidate_faculty_caches()
    return {
        "action": "deleted",
        "id": faculty_id,
        "status": "Removed",
        "message": f"Faculty {fac_name} removed successfully.",
    }


def assign_team_to_faculty(
    db: Session, payload: FacultyTeamAssignRequest, admin: Admin
) -> dict:
    try:
        fac = (
            db.execute(
                select(Faculty).where(Faculty.id == payload.faculty_id).with_for_update()
            )
            .scalars()
            .first()
        )
        if fac is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Faculty not found.")
        if fac.status != "Active":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Faculty {fac.name} is Inactive and cannot receive new team allocations.",
            )

        team = (
            db.execute(select(Team).where(Team.id == payload.team_id).with_for_update())
            .scalars()
            .first()
        )
        if team is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Registered team not found.")

        existing = (
            db.execute(
                select(FacultyTeamAllocation)
                .where(FacultyTeamAllocation.team_id == team.id)
                .with_for_update()
            )
            .scalars()
            .first()
        )
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Team {team.team_number} is already allocated. Use Reassign to transfer to another faculty.",
            )

        alloc = FacultyTeamAllocation(
            faculty_id=fac.id,
            team_id=team.id,
            allocated_by=admin.username,
        )
        db.add(alloc)
        team.approval_status = "PENDING"
        team.approved_by = None
        team.approved_at = None
        team.rejected_by = None
        team.rejected_at = None
        team.rejection_reason = None
        db.add(
            AllocationHistory(
                team_id=team.id,
                team_number=team.team_number,
                previous_faculty_id=None,
                new_faculty_id=fac.id,
                action="ALLOCATE",
                reason=(payload.reason or "").strip() or None,
                changed_by=admin.username,
            )
        )
        db.add(
            FacultyAuditLog(
                admin_id=admin.id,
                admin_username=admin.username,
                faculty_id=fac.id,
                action="ALLOCATE",
                details=f"Allocated team {team.team_number} to {fac.name}.",
            )
        )
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This team is already allocated to a faculty member.",
        ) from exc

    _invalidate_faculty_caches()
    return {
        "message": f"Team {team.team_number} allocated to {fac.name}.",
        "team_id": team.id,
        "team_number": team.team_number,
        "faculty_id": fac.id,
        "faculty_name": fac.name,
    }


def reassign_team_to_faculty(
    db: Session, team_id: int, payload: FacultyTeamReassignRequest, admin: Admin
) -> dict:
    try:
        new_fac = (
            db.execute(
                select(Faculty).where(Faculty.id == payload.new_faculty_id).with_for_update()
            )
            .scalars()
            .first()
        )
        if new_fac is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target faculty not found.")
        if new_fac.status != "Active":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Target faculty {new_fac.name} is Inactive.",
            )

        team = (
            db.execute(select(Team).where(Team.id == team_id).with_for_update())
            .scalars()
            .first()
        )
        if team is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found.")

        alloc = (
            db.execute(
                select(FacultyTeamAllocation)
                .where(FacultyTeamAllocation.team_id == team.id)
                .with_for_update()
            )
            .scalars()
            .first()
        )
        prev_fac_id = alloc.faculty_id if alloc is not None else None
        if prev_fac_id == new_fac.id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Team {team.team_number} is already assigned to {new_fac.name}.",
            )

        if alloc is None:
            alloc = FacultyTeamAllocation(
                faculty_id=new_fac.id,
                team_id=team.id,
                allocated_by=admin.username,
            )
            db.add(alloc)
            action = "ALLOCATE"
        else:
            alloc.faculty_id = new_fac.id
            alloc.allocated_by = admin.username
            action = "REASSIGN"
            team.allocation_version = int(getattr(team, "allocation_version", 1) or 1) + 1
            active_hist = (
                db.query(FacultySelectionHistory)
                .filter(
                    FacultySelectionHistory.team_id == team.id,
                    FacultySelectionHistory.is_active.is_(True),
                )
                .all()
            )
            for h in active_hist:
                h.is_active = False

        # New or reassigned faculty must review the team again.
        team.approval_status = "PENDING"
        team.approved_by = None
        team.approved_at = None
        team.rejected_by = None
        team.rejected_at = None
        team.rejection_reason = None

        db.add(
            AllocationHistory(
                team_id=team.id,
                team_number=team.team_number,
                previous_faculty_id=prev_fac_id,
                new_faculty_id=new_fac.id,
                action=action,
                reason=(payload.reason or "").strip() or None,
                changed_by=admin.username,
            )
        )
        db.add(
            FacultyAuditLog(
                admin_id=admin.id,
                admin_username=admin.username,
                faculty_id=new_fac.id,
                action=action,
                details=f"{action} team {team.team_number} to {new_fac.name}.",
            )
        )
        db.commit()
    except HTTPException:
        db.rollback()
        raise

    _invalidate_faculty_caches()
    return {
        "message": f"Team {team.team_number} assigned to {new_fac.name}.",
        "team_id": team.id,
        "team_number": team.team_number,
        "previous_faculty_id": prev_fac_id,
        "new_faculty_id": new_fac.id,
        "new_faculty_name": new_fac.name,
    }


def unallocate_team_from_faculty(
    db: Session, team_id: int, admin: Admin, *, reason: str | None = None
) -> dict:
    """Remove an active faculty-team allocation while preserving team, student, and history records."""
    try:
        team = (
            db.execute(select(Team).where(Team.id == team_id).with_for_update())
            .scalars()
            .first()
        )
        if team is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Team not found.",
            )

        alloc = (
            db.execute(
                select(FacultyTeamAllocation)
                .where(FacultyTeamAllocation.team_id == team.id)
                .with_for_update()
            )
            .scalars()
            .first()
        )
        if alloc is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Team {team.team_number} does not have an active faculty allocation.",
            )

        prev_fac_id = alloc.faculty_id
        _reset_team_allocation_state(db, team, cleared_by=admin.username)
        db.delete(alloc)
        db.add(
            AllocationHistory(
                team_id=team.id,
                team_number=team.team_number,
                previous_faculty_id=prev_fac_id,
                new_faculty_id=None,
                action="UNALLOCATE",
                reason=(reason or "").strip() or "Removed manually by administrator",
                changed_by=admin.username,
            )
        )
        db.add(
            FacultyAuditLog(
                admin_id=admin.id,
                admin_username=admin.username,
                faculty_id=prev_fac_id,
                action="UNALLOCATE",
                details=f"Removed faculty allocation for team {team.team_number}.",
            )
        )
        db.commit()
    except HTTPException:
        db.rollback()
        raise

    _invalidate_faculty_caches()
    return {
        "message": f"Removed faculty allocation for Team {team.team_number}.",
        "team_id": team.id,
        "team_number": team.team_number,
        "previous_faculty_id": prev_fac_id,
    }


def list_team_allocations_overview(
    db: Session,
    *,
    allocation_status: str | None = None,  # allocated | unallocated | all
    faculty_id: int | None = None,
    team_size: int | None = None,
    search: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    query = (
        db.query(Team)
        .options(
            selectinload(Team.members),
            joinedload(Team.faculty_allocation).joinedload(FacultyTeamAllocation.faculty),
        )
    )
    if team_size in (2, 3, 4):
        query = query.filter(Team.team_size == team_size)

    if allocation_status == "allocated":
        query = query.filter(Team.faculty_allocation.has())
    elif allocation_status == "unallocated":
        query = query.filter(~Team.faculty_allocation.has())

    if faculty_id is not None:
        query = query.filter(
            Team.faculty_allocation.has(FacultyTeamAllocation.faculty_id == faculty_id)
        )

    if search and search.strip():
        term = f"%{search.strip()}%"
        query = query.filter(
            (Team.team_number.ilike(term))
            | (Team.members.any(TeamMember.registration_number.ilike(term)))
            | (Team.members.any(TeamMember.student_name.ilike(term)))
        )

    total = query.count()
    total_pages = max(1, ceil(total / page_size))
    offset = (page - 1) * page_size
    teams = query.order_by(Team.team_number.asc()).offset(offset).limit(page_size).all()

    items = []
    for t in teams:
        members_sorted = sorted(t.members, key=lambda m: m.member_order)
        leader = next((m for m in members_sorted if m.is_leader), members_sorted[0])
        alloc = t.faculty_allocation
        items.append(
            {
                "team_id": t.id,
                "team_number": t.team_number,
                "team_size": t.team_size,
                "group_name": t.group_name,
                "leader_name": leader.student_name,
                "leader_registration_number": leader.registration_number,
                "submitted_at": t.submitted_at,
                "is_allocated": alloc is not None,
                "faculty_id": alloc.faculty_id if alloc else None,
                "faculty_name": alloc.faculty.name if (alloc and alloc.faculty) else None,
                "faculty_code": alloc.faculty.faculty_code if (alloc and alloc.faculty) else None,
                "allocated_at": alloc.allocated_at if alloc else None,
                "members": [
                    {
                        "id": m.id,
                        "student_name": m.student_name,
                        "registration_number": m.registration_number,
                        "section": m.section,
                        "gender": m.gender,
                        "is_leader": m.is_leader,
                    }
                    for m in members_sorted
                ],
            }
        )

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


def list_allocation_history(
    db: Session, *, team_id: int | None = None, limit: int = 100
) -> list[AllocationHistoryItem]:
    query = db.query(AllocationHistory)
    if team_id is not None:
        query = query.filter(AllocationHistory.team_id == team_id)
    rows = query.order_by(AllocationHistory.changed_at.desc(), AllocationHistory.id.desc()).limit(limit).all()

    fac_ids = {
        fid
        for r in rows
        for fid in (r.previous_faculty_id, r.new_faculty_id)
        if fid is not None
    }
    fac_names = {}
    if fac_ids:
        fac_names = {
            f.id: f.name
            for f in db.query(Faculty).filter(Faculty.id.in_(fac_ids)).all()
        }

    return [
        AllocationHistoryItem(
            id=r.id,
            team_id=r.team_id,
            team_number=r.team_number,
            previous_faculty_id=r.previous_faculty_id,
            previous_faculty_name=fac_names.get(r.previous_faculty_id),
            new_faculty_id=r.new_faculty_id,
            new_faculty_name=fac_names.get(r.new_faculty_id),
            action=r.action,
            reason=r.reason,
            changed_by=r.changed_by,
            changed_at=r.changed_at,
        )
        for r in rows
    ]


def get_faculty_dashboard_overview(db: Session) -> FacultyDashboardOverview:
    def _load_overview() -> dict:
        all_faculties = (
            db.query(Faculty)
            .options(selectinload(Faculty.subject_allocations))
            .order_by(Faculty.original_serial_number.asc())
            .all()
        )
        counts_map = _compute_faculty_counts_map(db, [f.id for f in all_faculties])
        summaries = [
            _serialize_faculty_summary(f, counts_map.get(f.id, (0, 0, 0)))
            for f in all_faculties
        ]

        total_faculty = len(summaries)
        active_faculty = sum(1 for f in summaries if f.status == "Active")
        inactive_faculty = total_faculty - active_faculty
        assigned_faculty = sum(1 for f in summaries if f.total_teams > 0)

        total_teams = db.query(func.count(Team.id)).scalar() or 0
        total_allocated = sum(f.total_teams for f in summaries)
        unallocated = max(0, int(total_teams) - int(total_allocated))

        total_2p = sum(f.two_p_teams for f in summaries)
        total_3p = sum(f.three_p_teams for f in summaries)
        total_4p = sum(f.four_p_teams for f in summaries)
        total_students_under_faculty = sum(f.total_students for f in summaries)

        without_teams = [f for f in summaries if f.total_teams == 0]
        workload_sorted = sorted(
            summaries, key=lambda x: (-x.total_teams, -x.total_students, x.original_serial_number)
        )
        missing_serials = detect_missing_serial_numbers(
            [f.original_serial_number for f in all_faculties]
        )

        return FacultyDashboardOverview(
            total_faculty=total_faculty,
            active_faculty=active_faculty,
            inactive_faculty=inactive_faculty,
            assigned_faculty=assigned_faculty,
            total_registered_teams=int(total_teams),
            total_allocated_teams=total_allocated,
            unallocated_teams=unallocated,
            total_two_p_teams=total_2p,
            total_three_p_teams=total_3p,
            total_four_p_teams=total_4p,
            total_students_under_faculty=total_students_under_faculty,
            faculty_without_teams=without_teams,
            faculty_workload=workload_sorted,
            missing_serial_numbers=missing_serials,
        ).model_dump()

    payload = cache_get_or_set_json(
        "faculty:dashboard:v1",
        15,
        _load_overview,
        validator=lambda d: isinstance(d, dict) and "total_faculty" in d,
    )
    return FacultyDashboardOverview(**payload)


def _build_selection_info(
    team: Team,
    alloc: FacultyTeamAllocation,
    fac: Faculty,
    academic_year: str = "III Year",
) -> FacultyGuideSelectionInfo:
    team_resp = serialize_team(team)
    return FacultyGuideSelectionInfo(
        team_number=team.team_number,
        team_size=team.team_size,
        academic_year=academic_year,
        faculty_id=fac.id,
        faculty_name=fac.name,
        faculty_department=fac.department,
        faculty_designation=fac.designation,
        allocated_at=alloc.allocated_at,
        approval_status=(team.approval_status or "PENDING").upper(),
        rejection_reason=team.rejection_reason,
        approved_at=team.approved_at,
        rejected_at=team.rejected_at,
        meeting_confirmed=bool(getattr(team, "meeting_confirmed_by_student", False)),
        meeting_confirmed_at=getattr(team, "meeting_confirmed_at", None),
        faculty_meeting_status=(
            getattr(team, "faculty_meeting_status", None) or "AWAITING_VERIFICATION"
        ),
        faculty_meeting_date=getattr(team, "faculty_meeting_date", None),
        next_meeting_date=getattr(team, "next_meeting_date", None),
        faculty_meeting_remarks=getattr(team, "faculty_meeting_remarks", None),
        members=team_resp.members,
    )


def _get_team_selection_history(db: Session, team_id: int) -> list[FacultySelectionHistoryItem]:
    rows = (
        db.query(FacultySelectionHistory)
        .options(joinedload(FacultySelectionHistory.faculty))
        .filter(FacultySelectionHistory.team_id == team_id)
        .order_by(FacultySelectionHistory.created_at.desc(), FacultySelectionHistory.id.desc())
        .all()
    )
    return [
        FacultySelectionHistoryItem(
            id=r.id,
            faculty_id=r.faculty_id,
            faculty_name=r.faculty.name if r.faculty else f"Faculty #{r.faculty_id}",
            faculty_department=r.faculty.department if r.faculty else None,
            faculty_designation=r.faculty.designation if r.faculty else None,
            selected_by_reg=r.selected_by_reg,
            meeting_confirmed=bool(r.meeting_confirmed),
            meeting_confirmed_at=r.meeting_confirmed_at,
            approval_status=r.approval_status,
            rejection_reason=r.rejection_reason,
            decided_at=r.decided_at,
            created_at=r.created_at,
        )
        for r in rows
    ]


def _build_year_faculty_options(
    db: Session, academic_year: str, team_size: int
) -> list[FacultyGuideOptionItem]:
    active_faculties = (
        db.query(Faculty)
        .filter(
            Faculty.status == "Active",
            Faculty.is_eligible_for_selection.is_(True),
        )
        .order_by(Faculty.original_serial_number.asc(), Faculty.id.asc())
        .all()
    )
    year_assigned_map = _compute_faculty_year_student_counts(db, academic_year)
    alloc_counts_rows = (
        db.query(FacultyTeamAllocation.faculty_id, func.count(FacultyTeamAllocation.id))
        .group_by(FacultyTeamAllocation.faculty_id)
        .all()
    )
    alloc_map = {int(fid): int(cnt) for fid, cnt in alloc_counts_rows}

    options: list[FacultyGuideOptionItem] = []
    for fac in active_faculties:
        cap = fac.ii_year_capacity if academic_year == "II Year" else fac.iii_year_capacity
        if cap is None or cap <= 0:
            continue
        assigned_students = year_assigned_map.get(fac.id, 0)
        remaining = max(0, int(cap) - assigned_students)
        allocated_teams = alloc_map.get(fac.id, 0)
        max_t = int(fac.max_teams if fac.max_teams is not None else 4)
        can_accommodate = team_size in (2, 3, 4) and remaining >= team_size
        options.append(
            FacultyGuideOptionItem(
                id=fac.id,
                faculty_code=fac.faculty_code,
                original_serial_number=fac.original_serial_number,
                name=fac.name,
                department=fac.department,
                designation=fac.designation,
                academic_year=academic_year,
                total_capacity=int(cap),
                assigned_students=assigned_students,
                max_teams=max_t,
                allocated_teams=allocated_teams,
                remaining_slots=remaining,
                can_accommodate=can_accommodate,
                is_full=(remaining < 2),
            )
        )
    return options


def get_student_faculty_guide_status(
    db: Session, student: Student
) -> StudentFacultyGuideStatusResponse:
    """Return Faculty Guide Selection status, locked/rejected selection, history, and year-eligible options."""
    team = get_student_team(db, student.id, student.registration_number)
    if team is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No registered team found for your account. Please complete team registration first.",
        )

    academic_year = _resolve_academic_year_label(student, team)
    team_resp = serialize_team(team)
    existing_alloc = (
        db.query(FacultyTeamAllocation)
        .options(joinedload(FacultyTeamAllocation.faculty))
        .filter(FacultyTeamAllocation.team_id == team.id)
        .first()
    )
    history = _get_team_selection_history(db, team.id)

    availability = get_portal_availability(db)
    server_available = availability.faculty_selection_available

    if existing_alloc is not None and existing_alloc.faculty is not None:
        approval_st = (team.approval_status or "PENDING").upper()
        if approval_st == "APPROVED":
            msg = "Faculty Guide Approved!"
        elif approval_st == "REJECTED":
            msg = "Your Faculty Has Rejected Your Team"
        else:
            msg = "Waiting for Faculty Approval"
        can_reselect = approval_st == "REJECTED"
        fac_options = (
            _build_year_faculty_options(db, academic_year, team.team_size)
            if (can_reselect and server_available)
            else []
        )
        return StudentFacultyGuideStatusResponse(
            server_available=server_available,
            already_selected=True,
            can_choose_another_faculty=can_reselect,
            academic_year=academic_year,
            message=msg,
            team=team_resp,
            selection=_build_selection_info(
                team, existing_alloc, existing_alloc.faculty, academic_year=academic_year
            ),
            selection_history=history,
            faculties=fac_options,
        )

    if not server_available:
        return StudentFacultyGuideStatusResponse(
            server_available=False,
            already_selected=False,
            can_choose_another_faculty=False,
            academic_year=academic_year,
            message=(
                "Faculty guide selection has not been started by the college administration. "
                "Please wait. Once the Faculty Selection Server is activated, the administration will notify you."
            ),
            team=team_resp,
            selection=None,
            selection_history=history,
            faculties=[],
        )

    options = _build_year_faculty_options(db, academic_year, team.team_size)
    return StudentFacultyGuideStatusResponse(
        server_available=True,
        already_selected=False,
        can_choose_another_faculty=False,
        academic_year=academic_year,
        message=None,
        team=team_resp,
        selection=None,
        selection_history=history,
        faculties=options,
    )


def select_student_faculty_guide(
    db: Session, student: Student, faculty_id: int, meeting_confirmed: bool = False
) -> StudentFacultyGuideSelectResponse:
    """Transactionally lock Team & Faculty rows, validate meeting confirmation & capacity, and record selection."""
    if not meeting_confirmed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="You must confirm that you have personally met the selected faculty guide before submitting.",
        )

    ensure_faculty_selection_available(db)

    team = get_student_team(db, student.id, student.registration_number)
    if team is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No registered team found for your account. Please complete team registration first.",
        )

    if team.team_size not in (2, 3, 4):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Team size must be 2, 3, or 4 members.",
        )

    academic_year = _resolve_academic_year_label(student, team)

    locked_team = (
        db.execute(select(Team).where(Team.id == team.id).with_for_update())
        .scalars()
        .first()
    )
    if locked_team is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found.")

    existing = (
        db.query(FacultyTeamAllocation)
        .filter(FacultyTeamAllocation.team_id == locked_team.id)
        .first()
    )
    current_approval = (getattr(locked_team, "approval_status", "PENDING") or "PENDING").upper()
    if existing is not None and current_approval != "REJECTED":
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Your team has already selected a faculty guide. Selection is locked.",
        )

    fac = (
        db.execute(select(Faculty).where(Faculty.id == faculty_id).with_for_update())
        .scalars()
        .first()
    )
    if fac is None:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Selected faculty member was not found.",
        )
    if fac.status != "Active" or not fac.is_eligible_for_selection:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Selected faculty member is not eligible for student selection.",
        )

    year_cap = fac.ii_year_capacity if academic_year == "II Year" else fac.iii_year_capacity
    if year_cap is None or year_cap <= 0:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Selected faculty member has no {academic_year} student slots available.",
        )

    year_counts = _compute_faculty_year_student_counts(db, academic_year)
    current_assigned_students = year_counts.get(fac.id, 0)
    if existing is not None and existing.faculty_id == fac.id:
        current_assigned_students = max(0, current_assigned_students - locked_team.team_size)
    remaining = int(year_cap) - current_assigned_students
    if current_assigned_students + locked_team.team_size > int(year_cap):
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Insufficient remaining {academic_year} capacity for {fac.name}: "
                f"{max(0, remaining)} student slot(s) left, but your team has {locked_team.team_size} members."
            ),
        )

    now = datetime.now(timezone.utc)
    previous_faculty_id = existing.faculty_id if existing is not None else None
    if existing is not None:
        db.delete(existing)
        db.flush()
        locked_team.allocation_version = int(getattr(locked_team, "allocation_version", 1) or 1) + 1
        active_hist = (
            db.query(FacultySelectionHistory)
            .filter(
                FacultySelectionHistory.team_id == locked_team.id,
                FacultySelectionHistory.is_active.is_(True),
            )
            .all()
        )
        for h in active_hist:
            h.is_active = False

    alloc = FacultyTeamAllocation(
        faculty_id=fac.id,
        team_id=locked_team.id,
        allocated_by=f"student:{student.registration_number}",
    )
    db.add(alloc)

    locked_team.approval_status = "PENDING"
    locked_team.approved_by = None
    locked_team.approved_at = None
    locked_team.rejected_by = None
    locked_team.rejected_at = None
    locked_team.rejection_reason = None
    locked_team.meeting_confirmed_by_student = True
    locked_team.meeting_confirmed_at = now
    locked_team.meeting_confirmed_faculty_id = fac.id
    locked_team.meeting_confirmed_by_reg = student.registration_number
    locked_team.faculty_meeting_status = "AWAITING_VERIFICATION"
    locked_team.faculty_meeting_remarks = None
    locked_team.faculty_meeting_date = None
    locked_team.next_meeting_date = None
    locked_team.faculty_meeting_verified_by = None
    locked_team.faculty_meeting_verified_at = None

    db.add(
        FacultySelectionHistory(
            team_id=locked_team.id,
            faculty_id=fac.id,
            selected_by_reg=student.registration_number,
            meeting_confirmed=True,
            meeting_confirmed_at=now,
            approval_status="PENDING",
        )
    )
    db.add(
        PortalAuditLog(
            actor_role="student",
            actor_identifier=student.registration_number,
            action="FACULTY_GUIDE_RESELECTED" if previous_faculty_id else "FACULTY_GUIDE_SELECTED",
            entity_type="team",
            entity_id=locked_team.id,
            team_id=locked_team.id,
            details=f"Selected {fac.name} (faculty_id={fac.id}) with meeting_confirmed=True",
        )
    )
    db.add(
        AllocationHistory(
            team_id=locked_team.id,
            team_number=locked_team.team_number,
            previous_faculty_id=previous_faculty_id,
            new_faculty_id=fac.id,
            action="REASSIGN" if previous_faculty_id else "ALLOCATE",
            reason=(
                "Student re-selected faculty guide after rejection"
                if previous_faculty_id
                else "Student portal faculty guide selection"
            ),
            changed_by=student.registration_number,
        )
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Your team has already selected a faculty guide.",
        ) from exc

    db.refresh(alloc)
    _invalidate_faculty_caches()

    return StudentFacultyGuideSelectResponse(
        ok=True,
        message="Faculty Guide Successfully Selected!",
        selection=_build_selection_info(locked_team, alloc, fac, academic_year=academic_year),
    )


INITIAL_FACULTY_PASSWORD = get_settings().DEFAULT_FACULTY_INITIAL_PASSWORD
FACULTY_EMAIL_DOMAIN = "rgmcet.edu.in"


def _normalize_faculty_username_base(faculty_name: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]", "", (faculty_name or "").strip().lower())
    return cleaned or "faculty"


def generate_unique_faculty_username(db: Session, faculty_name: str) -> str:
    """Generate facultyname@rgmcet.edu.in, appending numeric suffix starting at 2 on duplicates."""
    base = _normalize_faculty_username_base(faculty_name)
    candidate = f"{base}@{FACULTY_EMAIL_DOMAIN}"
    existing_usernames = {
        row[0].lower()
        for row in db.execute(
            select(FacultyAccount.username).where(
                func.lower(FacultyAccount.username).like(f"{base}%@{FACULTY_EMAIL_DOMAIN}")
            )
        ).all()
    }
    if candidate not in existing_usernames:
        return candidate
    suffix = 2
    while f"{base}{suffix}@{FACULTY_EMAIL_DOMAIN}" in existing_usernames:
        suffix += 1
    return f"{base}{suffix}@{FACULTY_EMAIL_DOMAIN}"


def serialize_faculty_account(account: FacultyAccount) -> FacultyAccountItem:
    return FacultyAccountItem(
        id=account.id,
        faculty_id=account.faculty_id,
        faculty_code=account.faculty.faculty_code if account.faculty else None,
        faculty_name=account.faculty_name,
        designation=account.faculty.designation if account.faculty else None,
        username=account.username,
        role=account.role,
        is_active=account.is_active,
        must_change_password=account.must_change_password,
        created_at=account.created_at,
        updated_at=account.updated_at,
    )


def list_faculty_accounts(db: Session) -> list[FacultyAccountItem]:
    accounts = (
        db.query(FacultyAccount)
        .options(joinedload(FacultyAccount.faculty))
        .order_by(FacultyAccount.id.asc())
        .all()
    )
    return [serialize_faculty_account(acc) for acc in accounts]


def create_faculty_account(
    db: Session,
    payload: FacultyAccountCreateRequest,
    admin: Admin,
) -> FacultyAccountItem:
    linked_faculty: Faculty | None = None
    if payload.faculty_id is not None:
        linked_faculty = (
            db.query(Faculty).filter(Faculty.id == payload.faculty_id).first()
        )
        if linked_faculty is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Referenced faculty record not found.",
            )
        existing_for_faculty = (
            db.query(FacultyAccount)
            .filter(FacultyAccount.faculty_id == linked_faculty.id)
            .first()
        )
        if existing_for_faculty is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Login account already exists for {linked_faculty.name} ({existing_for_faculty.username}).",
            )
        resolved_name = linked_faculty.name
    else:
        resolved_name = (payload.faculty_name or "").strip()
        matched_faculty = (
            db.query(Faculty)
            .filter(func.lower(Faculty.name) == resolved_name.lower())
            .first()
        )
        if matched_faculty is not None:
            existing_for_faculty = (
                db.query(FacultyAccount)
                .filter(FacultyAccount.faculty_id == matched_faculty.id)
                .first()
            )
            if existing_for_faculty is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Login account already exists for {matched_faculty.name} ({existing_for_faculty.username}).",
                )
            linked_faculty = matched_faculty
            resolved_name = matched_faculty.name

    if payload.email:
        username = payload.email.strip().lower()
        dup = (
            db.query(FacultyAccount)
            .filter(func.lower(FacultyAccount.username) == username)
            .first()
        )
        if dup is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Email '{username}' is already registered to another faculty account.",
            )
    else:
        username = generate_unique_faculty_username(db, resolved_name)

    if linked_faculty is not None and payload.designation and not linked_faculty.designation:
        linked_faculty.designation = payload.designation

    initial_pw = payload.initial_password or get_settings().DEFAULT_FACULTY_INITIAL_PASSWORD
    account = FacultyAccount(
        faculty_id=linked_faculty.id if linked_faculty else None,
        faculty_name=resolved_name,
        username=username,
        password_hash=hash_secret(initial_pw),
        role="faculty",
        is_active=True,
        must_change_password=True,
    )
    db.add(account)
    db.flush()
    db.add(
        FacultyAuditLog(
            admin_id=admin.id,
            admin_username=admin.username,
            faculty_id=linked_faculty.id if linked_faculty else None,
            action="CREATE",
            details=f"Created faculty login account {username} for {resolved_name}.",
        )
    )
    db.commit()
    db.refresh(account)
    if linked_faculty is not None:
        account.faculty = linked_faculty
    return serialize_faculty_account(account)


def provision_all_faculty_accounts(
    db: Session,
    admin: Admin,
) -> FacultyAccountProvisionAllResponse:
    existing_faculty_ids = {
        row[0]
        for row in db.execute(
            select(FacultyAccount.faculty_id).where(FacultyAccount.faculty_id.is_not(None))
        ).all()
    }
    faculties = (
        db.query(Faculty)
        .filter(Faculty.status == "Active")
        .order_by(Faculty.original_serial_number.asc())
        .all()
    )
    created_accounts: list[FacultyAccount] = []
    skipped_count = 0
    initial_hash = hash_secret(INITIAL_FACULTY_PASSWORD)

    for fac in faculties:
        if fac.id in existing_faculty_ids:
            skipped_count += 1
            continue
        username = generate_unique_faculty_username(db, fac.name)
        acc = FacultyAccount(
            faculty_id=fac.id,
            faculty_name=fac.name,
            username=username,
            password_hash=initial_hash,
            role="faculty",
            is_active=True,
            must_change_password=True,
        )
        acc.faculty = fac
        db.add(acc)
        created_accounts.append(acc)

    if created_accounts:
        db.add(
            FacultyAuditLog(
                admin_id=admin.id,
                admin_username=admin.username,
                faculty_id=None,
                action="CREATE",
                details=f"Provisioned {len(created_accounts)} faculty login account(s).",
            )
        )
    db.commit()
    for acc in created_accounts:
        db.refresh(acc)

    return FacultyAccountProvisionAllResponse(
        ok=True,
        created_count=len(created_accounts),
        skipped_count=skipped_count,
        accounts=[serialize_faculty_account(acc) for acc in created_accounts],
    )


def reset_faculty_account_password(
    db: Session,
    account_id: int,
    admin: Admin,
    new_password: str | None = None,
) -> FacultyAccountResetResponse:
    account = (
        db.query(FacultyAccount)
        .options(joinedload(FacultyAccount.faculty))
        .filter(FacultyAccount.id == account_id)
        .first()
    )
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Faculty login account not found.",
        )

    target_password = (new_password or "").strip() or INITIAL_FACULTY_PASSWORD
    account.password_hash = hash_secret(target_password)
    account.must_change_password = new_password is None
    db.add(
        FacultyAuditLog(
            admin_id=admin.id,
            admin_username=admin.username,
            faculty_id=account.faculty_id,
            action="UPDATE",
            details=f"Reset password for faculty account {account.username}.",
        )
    )
    db.commit()
    db.refresh(account)
    return FacultyAccountResetResponse(
        ok=True,
        message=f"Password updated for {account.username}.",
        account=serialize_faculty_account(account),
    )


def update_faculty_account_email(
    db: Session,
    account_id: int,
    payload: FacultyAccountEmailUpdateRequest,
    admin: Admin,
) -> FacultyAccountItem:
    account = (
        db.query(FacultyAccount)
        .options(joinedload(FacultyAccount.faculty))
        .filter(FacultyAccount.id == account_id)
        .first()
    )
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Faculty login account not found.",
        )

    new_email = payload.email.strip().lower()
    dup = (
        db.query(FacultyAccount)
        .filter(
            func.lower(FacultyAccount.username) == new_email,
            FacultyAccount.id != account.id,
        )
        .first()
    )
    if dup is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Email '{new_email}' is already used by another faculty account.",
        )

    old_email = account.username
    account.username = new_email
    if account.faculty is not None:
        fac_email_conflict = (
            db.query(Faculty)
            .filter(
                func.lower(Faculty.email) == new_email,
                Faculty.id != account.faculty.id,
            )
            .first()
        )
        if fac_email_conflict is None and (
            not account.faculty.email
            or account.faculty.email.strip().lower() == old_email.strip().lower()
        ):
            account.faculty.email = new_email

    db.add(
        FacultyAuditLog(
            admin_id=admin.id,
            admin_username=admin.username,
            faculty_id=account.faculty_id,
            action="UPDATE",
            details=f"Updated faculty email from {old_email} to {new_email}.",
        )
    )
    db.commit()
    db.refresh(account)
    return serialize_faculty_account(account)


def toggle_faculty_account_active(
    db: Session,
    account_id: int,
    is_active: bool,
    admin: Admin,
) -> FacultyAccountItem:
    account = (
        db.query(FacultyAccount)
        .options(joinedload(FacultyAccount.faculty))
        .filter(FacultyAccount.id == account_id)
        .first()
    )
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Faculty login account not found.",
        )
    account.is_active = bool(is_active)
    db.add(
        FacultyAuditLog(
            admin_id=admin.id,
            admin_username=admin.username,
            faculty_id=account.faculty_id,
            action="ACTIVATE" if is_active else "DEACTIVATE",
            details=f"{'Activated' if is_active else 'Deactivated'} faculty login account {account.username}.",
        )
    )
    db.commit()
    db.refresh(account)
    return serialize_faculty_account(account)


def delete_faculty_account(
    db: Session,
    account_id: int,
    admin: Admin,
) -> dict:
    account = (
        db.query(FacultyAccount)
        .filter(FacultyAccount.id == account_id)
        .first()
    )
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Faculty login account not found.",
        )

    if account.faculty_id is not None:
        alloc_count = (
            db.query(func.count(FacultyTeamAllocation.id))
            .filter(FacultyTeamAllocation.faculty_id == account.faculty_id)
            .scalar()
            or 0
        )
        if int(alloc_count) > 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Cannot delete account '{account.username}' because {alloc_count} team(s) are currently "
                    "allocated to this faculty member. Deactivate the account or reassign teams first."
                ),
            )

    deleted_username = account.username
    linked_fid = account.faculty_id
    db.delete(account)
    db.add(
        FacultyAuditLog(
            admin_id=admin.id,
            admin_username=admin.username,
            faculty_id=linked_fid,
            action="DEACTIVATE",
            details=f"Deleted faculty login account {deleted_username}.",
        )
    )
    db.commit()
    return {
        "ok": True,
        "message": f"Deleted faculty login account {deleted_username}.",
    }


def _serialize_evaluation(ev: TeamEvaluation) -> TeamEvaluationItem:
    return TeamEvaluationItem(
        team_id=ev.team_id,
        assignment_status=ev.assignment_status,
        project_title=ev.project_title,
        submission_url=ev.submission_url,
        evaluation_marks=float(ev.evaluation_marks) if ev.evaluation_marks is not None else None,
        evaluation_remarks=ev.evaluation_remarks,
        evaluated_by=ev.evaluated_by,
        evaluated_at=ev.evaluated_at,
    )


def upsert_faculty_team_evaluation(
    db: Session,
    faculty_account: FacultyAccount,
    team_id: int,
    payload: TeamEvaluationUpdateRequest,
) -> TeamEvaluationItem:
    if faculty_account.faculty_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your faculty account is not linked to a faculty supervisor record.",
        )

    alloc = (
        db.query(FacultyTeamAllocation)
        .filter(
            FacultyTeamAllocation.team_id == team_id,
            FacultyTeamAllocation.faculty_id == faculty_account.faculty_id,
        )
        .first()
    )
    if alloc is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only evaluate teams allocated to you.",
        )

    ev = db.query(TeamEvaluation).filter(TeamEvaluation.team_id == team_id).first()
    now = datetime.now(timezone.utc)
    if ev is None:
        ev = TeamEvaluation(
            team_id=team_id,
            faculty_id=faculty_account.faculty_id,
        )
        db.add(ev)

    ev.faculty_id = faculty_account.faculty_id
    ev.assignment_status = payload.assignment_status
    ev.project_title = (payload.project_title or "").strip() or None
    ev.submission_url = (payload.submission_url or "").strip() or None
    ev.evaluation_marks = (
        Decimal(str(payload.evaluation_marks)).quantize(Decimal("0.01"))
        if payload.evaluation_marks is not None
        else None
    )
    ev.evaluation_remarks = (payload.evaluation_remarks or "").strip() or None
    ev.evaluated_by = faculty_account.username
    ev.evaluated_at = now
    db.commit()
    db.refresh(ev)
    return _serialize_evaluation(ev)


def _try_auto_link_faculty_account(
    db: Session,
    faculty_account: FacultyAccount,
) -> int | None:
    """Link an unlinked FacultyAccount to an unowned Faculty row when name matches uniquely."""
    if faculty_account.faculty_id is not None:
        return faculty_account.faculty_id

    raw_name = (faculty_account.faculty_name or "").strip().lower()
    if not raw_name:
        return None

    def _strip_title(value: str) -> str:
        cleaned = value.lower().strip()
        for prefix in ("dr.", "dr ", "mr.", "mr ", "ms.", "ms ", "mrs.", "mrs ", "prof.", "prof "):
            if cleaned.startswith(prefix):
                cleaned = cleaned[len(prefix):].strip()
        return " ".join(cleaned.replace(".", " ").split())

    target_norm = _strip_title(raw_name)
    taken_ids = {
        row[0]
        for row in db.execute(
            select(FacultyAccount.faculty_id).where(FacultyAccount.faculty_id.is_not(None))
        ).all()
    }
    candidates = db.query(Faculty).filter(Faculty.status == "Active").all()
    exact = [f for f in candidates if f.id not in taken_ids and f.name.strip().lower() == raw_name]
    matched = exact[0] if len(exact) == 1 else None
    if matched is None and target_norm:
        norm_matches = [
            f for f in candidates if f.id not in taken_ids and _strip_title(f.name) == target_norm
        ]
        if len(norm_matches) == 1:
            matched = norm_matches[0]

    if matched is None:
        return None

    faculty_account.faculty_id = matched.id
    faculty_account.faculty_name = matched.name
    db.commit()
    db.refresh(faculty_account)
    return matched.id


def get_faculty_portal_dashboard(
    db: Session,
    faculty_account: FacultyAccount,
) -> FacultyPortalDashboardResponse:
    if faculty_account.faculty_id is None:
        _try_auto_link_faculty_account(db, faculty_account)
    account_item = serialize_faculty_account(faculty_account)
    availability = get_portal_availability(db)
    if faculty_account.faculty_id is None:
        return FacultyPortalDashboardResponse(
            account=account_item,
            faculty_selection_status=availability.faculty_selection_status,
            faculty_profile=None,
            allocated_teams=[],
            evaluations={},
        )
    details = get_faculty_details(db, faculty_account.faculty_id)
    team_ids = [t.team_id for t in details.assigned_teams]
    evaluations: dict[int, TeamEvaluationItem] = {}
    if team_ids:
        ev_rows = (
            db.query(TeamEvaluation)
            .filter(TeamEvaluation.team_id.in_(team_ids))
            .all()
        )
        evaluations = {ev.team_id: _serialize_evaluation(ev) for ev in ev_rows}
    return FacultyPortalDashboardResponse(
        account=account_item,
        faculty_selection_status=availability.faculty_selection_status,
        faculty_profile=details,
        allocated_teams=details.assigned_teams,
        evaluations=evaluations,
    )


def get_faculty_assigned_team_detail(
    db: Session,
    faculty_account: FacultyAccount,
    team_id: int,
) -> FacultyAllocatedTeamItem:
    team = db.query(Team).filter(Team.id == team_id).first()
    if team is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Team not found.",
        )
    if faculty_account.faculty_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your faculty account is not linked to a faculty supervisor record.",
        )
    dash = get_faculty_portal_dashboard(db, faculty_account)
    for item in dash.allocated_teams:
        if item.team_id == team_id:
            return item
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="You do not have permission to access another faculty member's team.",
    )


def decide_faculty_team_approval(
    db: Session,
    faculty_account: FacultyAccount,
    team_id: int,
    *,
    approve: bool,
    rejection_reason: str | None = None,
) -> TeamApprovalDecisionResponse:
    if faculty_account.faculty_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your faculty account is not linked to a faculty supervisor record.",
        )

    if not approve:
        cleaned_reason = " ".join((rejection_reason or "").strip().split())
        if len(cleaned_reason) < 3:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Rejection reason is required (minimum 3 characters).",
            )
    else:
        cleaned_reason = None

    locked_team = (
        db.execute(select(Team).where(Team.id == team_id).with_for_update())
        .scalars()
        .first()
    )
    if locked_team is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Team not found.",
        )

    alloc = (
        db.query(FacultyTeamAllocation)
        .filter(FacultyTeamAllocation.team_id == locked_team.id)
        .first()
    )
    if alloc is None or alloc.faculty_id != faculty_account.faculty_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only approve or reject teams assigned to you.",
        )

    current_status = getattr(locked_team, "approval_status", "PENDING") or "PENDING"
    if current_status != "PENDING":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Team {locked_team.team_number} has already been {current_status.lower()}.",
        )

    now = datetime.now(timezone.utc)
    if approve:
        locked_team.approval_status = "APPROVED"
        locked_team.approved_by = faculty_account.faculty_id
        locked_team.approved_at = now
        locked_team.rejected_by = None
        locked_team.rejected_at = None
        locked_team.rejection_reason = None
        msg = f"Team {locked_team.team_number} has been approved."
    else:
        locked_team.approval_status = "REJECTED"
        locked_team.rejected_by = faculty_account.faculty_id
        locked_team.rejected_at = now
        locked_team.rejection_reason = cleaned_reason
        locked_team.approved_by = None
        locked_team.approved_at = None
        msg = f"Team {locked_team.team_number} has been rejected."

    latest_hist = (
        db.query(FacultySelectionHistory)
        .filter(
            FacultySelectionHistory.team_id == locked_team.id,
            FacultySelectionHistory.faculty_id == faculty_account.faculty_id,
        )
        .order_by(FacultySelectionHistory.id.desc())
        .first()
    )
    if latest_hist is not None:
        latest_hist.approval_status = locked_team.approval_status
        latest_hist.rejection_reason = locked_team.rejection_reason
        latest_hist.decided_by_faculty_id = faculty_account.faculty_id
        latest_hist.decided_at = now
    else:
        db.add(
            FacultySelectionHistory(
                team_id=locked_team.id,
                faculty_id=faculty_account.faculty_id,
                selected_by_reg="existing",
                meeting_confirmed=bool(getattr(locked_team, "meeting_confirmed_by_student", False)),
                meeting_confirmed_at=getattr(locked_team, "meeting_confirmed_at", None),
                approval_status=locked_team.approval_status,
                rejection_reason=locked_team.rejection_reason,
                decided_by_faculty_id=faculty_account.faculty_id,
                decided_at=now,
            )
        )

    db.add(
        PortalAuditLog(
            actor_role="faculty",
            actor_identifier=faculty_account.username,
            action=f"TEAM_{locked_team.approval_status}",
            entity_type="team",
            entity_id=locked_team.id,
            team_id=locked_team.id,
            details=locked_team.rejection_reason or "Approved by assigned faculty",
        )
    )

    db.commit()
    db.refresh(locked_team)
    _invalidate_faculty_caches()

    try:
        from app.services.email_service import dispatch_team_approval_emails_background

        dispatch_team_approval_emails_background(
            locked_team.id,
            faculty_account.faculty_name,
            locked_team.approval_status,
            locked_team.rejection_reason,
        )
    except Exception:
        pass

    return TeamApprovalDecisionResponse(
        ok=True,
        message=msg,
        team_id=locked_team.id,
        team_number=locked_team.team_number,
        approval_status=locked_team.approval_status,
        approved_at=locked_team.approved_at,
        rejected_at=locked_team.rejected_at,
        rejection_reason=locked_team.rejection_reason,
    )


def clear_faculty_assigned_teams(
    db: Session,
    faculty_account: FacultyAccount,
    payload: FacultyClearAssignedTeamsRequest,
) -> FacultyClearAssignedTeamsResponse:
    """Scope A: Auditable unassignment of only the authenticated faculty member's assigned teams."""
    if faculty_account.faculty_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your faculty account is not linked to a faculty supervisor record.",
        )

    if (payload.confirm_text or "").strip().upper() != "CLEAR MY TEAMS":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Type 'CLEAR MY TEAMS' to confirm clearing your assigned teams.",
        )

    allocs = (
        db.query(FacultyTeamAllocation)
        .options(joinedload(FacultyTeamAllocation.team))
        .filter(FacultyTeamAllocation.faculty_id == faculty_account.faculty_id)
        .all()
    )
    if not allocs:
        return FacultyClearAssignedTeamsResponse(
            ok=True,
            cleared_count=0,
            affected_team_numbers=[],
            message="No assigned teams to clear.",
        )

    cleaned_reason = (payload.reason or "").strip() or "Faculty Clear All Assigned Teams"
    affected_numbers: list[str] = []

    try:
        for alloc in allocs:
            t_num = alloc.team.team_number if alloc.team else f"TEAM-{alloc.team_id}"
            affected_numbers.append(t_num)
            db.add(
                AllocationHistory(
                    team_id=alloc.team_id,
                    team_number=t_num,
                    previous_faculty_id=faculty_account.faculty_id,
                    new_faculty_id=None,
                    action="UNALLOCATE",
                    reason=cleaned_reason,
                    changed_by=faculty_account.username,
                )
            )
            if alloc.team is not None:
                _reset_team_allocation_state(db, alloc.team, cleared_by=faculty_account.username)
            db.delete(alloc)

        db.add(
            FacultyAuditLog(
                admin_id=None,
                admin_username=faculty_account.username,
                faculty_id=faculty_account.faculty_id,
                action="UNALLOCATE",
                details=(
                    f"Faculty {faculty_account.username} cleared {len(affected_numbers)} assigned "
                    f"team(s): {', '.join(affected_numbers)}. Reason: {cleaned_reason}"
                ),
            )
        )
        db.commit()
        _invalidate_faculty_caches()
    except Exception:
        db.rollback()
        raise

    return FacultyClearAssignedTeamsResponse(
        ok=True,
        cleared_count=len(affected_numbers),
        affected_team_numbers=affected_numbers,
        message=(
            f"Unassigned {len(affected_numbers)} team(s) from your portal while preserving "
            "all student, team, and review history records."
        ),
    )


def verify_faculty_team_meeting(
    db: Session,
    faculty_account: FacultyAccount,
    team_id: int,
    payload: FacultyMeetingVerifyRequest,
) -> FacultyMeetingVerifyResponse:
    """Verify whether an assigned team actually completed their meeting with the faculty."""
    if faculty_account.faculty_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your faculty account is not linked to a faculty supervisor record.",
        )

    team = db.query(Team).filter(Team.id == team_id).first()
    if team is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Team not found.",
        )

    alloc = (
        db.query(FacultyTeamAllocation)
        .filter(FacultyTeamAllocation.team_id == team.id)
        .first()
    )
    if alloc is None or alloc.faculty_id != faculty_account.faculty_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only verify meetings for teams assigned to you.",
        )

    now = datetime.now(timezone.utc)
    cleaned_remarks = (
        " ".join(payload.remarks.strip().split()) if payload.remarks else None
    )
    team.faculty_meeting_status = payload.status
    team.faculty_meeting_remarks = cleaned_remarks or None
    team.faculty_meeting_date = payload.meeting_date
    team.next_meeting_date = payload.next_meeting_date
    team.faculty_meeting_verified_by = faculty_account.faculty_id
    team.faculty_meeting_verified_at = now

    db.add(
        PortalAuditLog(
            actor_role="faculty",
            actor_identifier=faculty_account.username,
            action=f"MEETING_{payload.status}",
            entity_type="team",
            entity_id=team.id,
            team_id=team.id,
            details=cleaned_remarks or f"Marked meeting {payload.status}",
        )
    )
    db.commit()
    db.refresh(team)

    return FacultyMeetingVerifyResponse(
        ok=True,
        message=f"Meeting status for Team {team.team_number} updated to {payload.status.replace('_', ' ').title()}.",
        team_id=team.id,
        faculty_meeting_status=team.faculty_meeting_status,
        faculty_meeting_date=team.faculty_meeting_date,
        next_meeting_date=team.next_meeting_date,
        faculty_meeting_remarks=team.faculty_meeting_remarks,
        faculty_meeting_verified_at=team.faculty_meeting_verified_at,
    )


def _reset_team_allocation_state(
    db: Session,
    team: Team,
    *,
    cleared_by: str,
) -> None:
    """Reset a team to NOT_SELECTED while preserving historical selection/title records."""
    now = datetime.now(timezone.utc)
    team.approval_status = "NOT_SELECTED"
    team.approved_by = None
    team.approved_at = None
    team.rejected_by = None
    team.rejected_at = None
    team.rejection_reason = None
    team.meeting_confirmed_by_student = False
    team.meeting_confirmed_at = None
    team.meeting_confirmed_faculty_id = None
    team.meeting_confirmed_by_reg = None
    team.faculty_meeting_status = "AWAITING_VERIFICATION"
    team.faculty_meeting_remarks = None
    team.faculty_meeting_date = None
    team.next_meeting_date = None
    team.faculty_meeting_verified_by = None
    team.faculty_meeting_verified_at = None
    team.allocation_version = int(getattr(team, "allocation_version", 1) or 1) + 1

    hist_rows = (
        db.query(FacultySelectionHistory)
        .filter(
            FacultySelectionHistory.team_id == team.id,
            FacultySelectionHistory.is_active.is_(True),
        )
        .all()
    )
    for h in hist_rows:
        h.is_active = False
        h.cleared_by = cleared_by
        h.cleared_at = now


def clear_all_faculty_allocations(
    db: Session,
    admin: Admin,
    reason: str | None = None,
) -> dict:
    """Transactionally clear all active faculty allocations and reset affected teams to NOT_SELECTED."""
    allocs = (
        db.query(FacultyTeamAllocation)
        .options(joinedload(FacultyTeamAllocation.team))
        .all()
    )
    if not allocs:
        return {"ok": True, "cleared_count": 0, "message": "No active faculty allocations to clear."}

    cleaned_reason = (reason or "").strip() or "Cleared all faculty allocations by administrator"
    cleared_numbers: list[str] = []
    try:
        for alloc in allocs:
            prev_fac_id = alloc.faculty_id
            t = alloc.team
            t_num = t.team_number if t else f"TEAM-{alloc.team_id}"
            cleared_numbers.append(t_num)
            if t is not None:
                _reset_team_allocation_state(db, t, cleared_by=admin.username)
            db.add(
                AllocationHistory(
                    team_id=alloc.team_id,
                    team_number=t_num,
                    previous_faculty_id=prev_fac_id,
                    new_faculty_id=None,
                    action="UNALLOCATE",
                    reason=cleaned_reason,
                    changed_by=admin.username,
                )
            )
            db.delete(alloc)

        db.add(
            FacultyAuditLog(
                admin_id=admin.id,
                admin_username=admin.username,
                faculty_id=None,
                action="UNALLOCATE",
                details=f"Admin {admin.username} cleared {len(cleared_numbers)} faculty allocations.",
            )
        )
        db.commit()
        _invalidate_faculty_caches()
    except Exception:
        db.rollback()
        raise

    return {
        "ok": True,
        "cleared_count": len(cleared_numbers),
        "affected_team_numbers": cleared_numbers,
        "message": f"Cleared {len(cleared_numbers)} active faculty allocation(s). Affected teams must select a faculty guide again.",
    }
