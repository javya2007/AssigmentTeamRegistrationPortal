from __future__ import annotations

from datetime import datetime, timezone
import logging

from fastapi import HTTPException, UploadFile, status
from sqlalchemy.orm import Session, defer, joinedload, selectinload

logger = logging.getLogger(__name__)

from app.models import (
    FacultyAccount,
    FacultyTeamAllocation,
    PortalAuditLog,
    Student,
    Team,
    WeeklyActivity,
    WeeklyActivityAttachment,
    WeeklyProgress,
)
from app.schemas import (
    AdminWeeklyActivityMonitoringResponse,
    FacultyWeeklyActivitiesResponse,
    WeeklyActivityAttachmentItem,
    WeeklyActivityCreateRequest,
    WeeklyActivityItem,
    WeeklyActivityReviewRequest,
    WeeklyActivityUpdateRequest,
    WeeklyProgressEntryItem,
    WeeklyProgressUpdateRequest,
)
from app.services.validation import resolve_team_academic_year

_MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024  # 5 MB
_ALLOWED_ATTACHMENT_TYPES = {
    "application/pdf",
    "image/jpeg",
    "image/png",
    "image/webp",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def _serialize_attachment(att: WeeklyActivityAttachment) -> WeeklyActivityAttachmentItem:
    return WeeklyActivityAttachmentItem(
        id=att.id,
        attachment_kind=att.attachment_kind,
        file_name=att.file_name,
        content_type=att.content_type,
        file_size_bytes=att.file_size_bytes,
        uploaded_by=att.uploaded_by,
        uploaded_at=att.uploaded_at,
    )


def _serialize_activity(act: WeeklyActivity) -> WeeklyActivityItem:
    team_num = act.team.team_number if act.team else f"TEAM-{act.team_id}"
    acad_year, _, _ = resolve_team_academic_year(team_num)
    entries = sorted(act.progress_entries or [], key=lambda p: p.id)
    latest = entries[-1] if entries else None
    current_status = latest.status if latest else "NOT_STARTED"
    today = datetime.now(timezone.utc).date()
    days_left = (act.due_date - today).days
    is_overdue = current_status != "COMPLETED" and act.due_date < today
    due_soon = current_status != "COMPLETED" and 0 <= days_left <= 2

    history = [
        WeeklyProgressEntryItem(
            id=p.id,
            status=p.status,
            work_summary=p.work_summary,
            work_completed=getattr(p, "work_completed", None),
            challenges_faced=getattr(p, "challenges_faced", None),
            github_url=getattr(p, "github_url", None),
            deployment_url=getattr(p, "deployment_url", None),
            faculty_remarks=getattr(p, "faculty_remarks", None),
            reviewed_at=getattr(p, "reviewed_at", None),
            submitted_by=p.submitted_by,
            submitted_at=p.submitted_at,
            attachments=[_serialize_attachment(a) for a in (getattr(p, "attachments", None) or [])],
        )
        for p in reversed(entries)
    ]
    latest_attachments = (
        [_serialize_attachment(a) for a in (getattr(latest, "attachments", None) or [])]
        if latest is not None
        else []
    )

    return WeeklyActivityItem(
        id=act.id,
        faculty_id=act.faculty_id,
        faculty_name=act.faculty.name if act.faculty else None,
        team_id=act.team_id,
        team_number=team_num,
        academic_year=acad_year,
        week_number=act.week_number,
        title=act.title,
        description=act.description,
        expected_work=act.expected_work,
        requirements=getattr(act, "requirements", None),
        reference_links=getattr(act, "reference_links", None),
        instructions=getattr(act, "instructions", None),
        is_locked=bool(getattr(act, "is_locked", False)),
        review_status=getattr(act, "review_status", None),
        faculty_remarks=(
            getattr(act, "faculty_remarks", None)
            or (getattr(latest, "faculty_remarks", None) if latest else None)
        ),
        reviewed_at=getattr(act, "reviewed_at", None),
        start_date=act.start_date,
        due_date=act.due_date,
        current_status=current_status,
        work_summary=latest.work_summary if latest else None,
        work_completed=getattr(latest, "work_completed", None) if latest else None,
        challenges_faced=getattr(latest, "challenges_faced", None) if latest else None,
        github_url=getattr(latest, "github_url", None) if latest else None,
        deployment_url=getattr(latest, "deployment_url", None) if latest else None,
        submitted_by=latest.submitted_by if latest else None,
        submitted_at=latest.submitted_at if latest else None,
        is_overdue=is_overdue,
        due_soon=due_soon,
        created_at=act.created_at,
        updated_at=act.updated_at,
        attachments=latest_attachments,
        progress_history=history,
    )


def _load_activity_query(db: Session):
    return db.query(WeeklyActivity).options(
        joinedload(WeeklyActivity.team).joinedload(Team.members),
        joinedload(WeeklyActivity.faculty),
        selectinload(WeeklyActivity.progress_entries)
        .selectinload(WeeklyProgress.attachments)
        .defer(WeeklyActivityAttachment.file_data),
    )


def list_faculty_weekly_activities(
    db: Session,
    faculty_account: FacultyAccount,
    academic_year: str | None = None,
) -> FacultyWeeklyActivitiesResponse:
    if faculty_account.faculty_id is None:
        return FacultyWeeklyActivitiesResponse(
            total_activities=0,
            completed_count=0,
            in_progress_count=0,
            not_started_count=0,
            overdue_count=0,
            activities=[],
        )

    try:
        rows = (
            _load_activity_query(db)
            .filter(WeeklyActivity.faculty_id == faculty_account.faculty_id)
            .order_by(WeeklyActivity.week_number.desc(), WeeklyActivity.due_date.asc())
            .all()
        )
    except Exception:
        logger.exception(
            "WEEKLY_ACTIVITY_QUERY_FAILED faculty_id=%s",
            faculty_account.faculty_id,
            extra={"role": "faculty", "error_code": "WEEKLY_ACTIVITY_QUERY_FAILED"},
        )
        raise

    items = [_serialize_activity(r) for r in rows]
    if academic_year and academic_year.strip() and academic_year.strip().lower() != "all years":
        target = academic_year.strip().lower()
        items = [i for i in items if i.academic_year.lower() == target]

    completed = sum(1 for i in items if i.current_status == "COMPLETED")
    in_progress = sum(1 for i in items if i.current_status == "IN_PROGRESS")
    not_started = sum(1 for i in items if i.current_status == "NOT_STARTED")
    submitted = sum(1 for i in items if i.current_status in ("SUBMITTED", "UNDER_REVIEW"))
    rev_req = sum(1 for i in items if i.current_status == "REVISION_REQUIRED")
    overdue = sum(1 for i in items if i.is_overdue)

    return FacultyWeeklyActivitiesResponse(
        total_activities=len(items),
        completed_count=completed,
        in_progress_count=in_progress,
        not_started_count=not_started,
        submitted_count=submitted,
        revision_required_count=rev_req,
        overdue_count=overdue,
        activities=items,
    )


def _create_for_single_team(
    db: Session,
    faculty_account: FacultyAccount,
    team_id: int,
    payload: WeeklyActivityCreateRequest,
) -> WeeklyActivity:
    team = db.query(Team).filter(Team.id == team_id).first()
    if team is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Team #{team_id} not found.")

    alloc = (
        db.query(FacultyTeamAllocation)
        .filter(FacultyTeamAllocation.team_id == team.id)
        .first()
    )
    if alloc is None or alloc.faculty_id != faculty_account.faculty_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only create weekly activities for teams assigned to you.",
        )

    if (getattr(team, "approval_status", "PENDING") or "PENDING").upper() != "APPROVED":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Team {team.team_number} must be approved before assigning weekly activities.",
        )

    act = WeeklyActivity(
        faculty_id=faculty_account.faculty_id,
        team_id=team.id,
        week_number=payload.week_number,
        title=payload.title,
        description=payload.description,
        expected_work=payload.expected_work,
        requirements=(payload.requirements or "").strip() or None,
        reference_links=(payload.reference_links or "").strip() or None,
        instructions=(payload.instructions or "").strip() or None,
        start_date=payload.start_date,
        due_date=payload.due_date,
    )
    db.add(act)
    db.flush()
    db.add(
        PortalAuditLog(
            actor_role="faculty",
            actor_identifier=faculty_account.username,
            action="WEEKLY_ACTIVITY_CREATED",
            entity_type="weekly_activity",
            entity_id=act.id,
            team_id=team.id,
            details=f"Week {payload.week_number}: {payload.title}",
        )
    )
    return act


def create_faculty_weekly_activity(
    db: Session,
    faculty_account: FacultyAccount,
    payload: WeeklyActivityCreateRequest,
) -> WeeklyActivityItem:
    if faculty_account.faculty_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your faculty account is not linked to a faculty supervisor record.",
        )
    target_id = payload.team_id or (payload.team_ids[0] if payload.team_ids else None)
    if target_id is None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="team_id is required.")

    act = _create_for_single_team(db, faculty_account, target_id, payload)
    db.commit()
    refreshed = _load_activity_query(db).filter(WeeklyActivity.id == act.id).one()
    return _serialize_activity(refreshed)


def create_faculty_weekly_activities_bulk(
    db: Session,
    faculty_account: FacultyAccount,
    payload: WeeklyActivityCreateRequest,
) -> list[WeeklyActivityItem]:
    if faculty_account.faculty_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your faculty account is not linked to a faculty supervisor record.",
        )
    raw_ids = list(payload.team_ids or ([] if payload.team_id is None else [payload.team_id]))
    unique_ids = list(dict.fromkeys(int(tid) for tid in raw_ids))
    if not unique_ids:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Select at least one team.")

    created: list[WeeklyActivity] = []
    try:
        for tid in unique_ids:
            created.append(_create_for_single_team(db, faculty_account, tid, payload))
        db.commit()
    except Exception:
        db.rollback()
        raise

    ids = [c.id for c in created]
    rows = _load_activity_query(db).filter(WeeklyActivity.id.in_(ids)).all()
    return [_serialize_activity(r) for r in rows]


def update_faculty_weekly_activity(
    db: Session,
    faculty_account: FacultyAccount,
    activity_id: int,
    payload: WeeklyActivityUpdateRequest,
) -> WeeklyActivityItem:
    if faculty_account.faculty_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your faculty account is not linked to a faculty supervisor record.",
        )

    act = _load_activity_query(db).filter(WeeklyActivity.id == activity_id).first()
    if act is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Weekly activity not found.",
        )
    if act.faculty_id != faculty_account.faculty_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only edit weekly activities you created.",
        )

    if payload.week_number is not None:
        act.week_number = payload.week_number
    if payload.title is not None:
        act.title = " ".join(payload.title.strip().split())
    if payload.description is not None:
        act.description = " ".join(payload.description.strip().split())
    if payload.expected_work is not None:
        act.expected_work = " ".join(payload.expected_work.strip().split())
    if payload.requirements is not None:
        act.requirements = payload.requirements.strip() or None
    if payload.reference_links is not None:
        act.reference_links = payload.reference_links.strip() or None
    if payload.instructions is not None:
        act.instructions = payload.instructions.strip() or None
    if payload.start_date is not None:
        act.start_date = payload.start_date
    if payload.due_date is not None:
        act.due_date = payload.due_date

    if act.due_date < act.start_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Due date must be on or after start date.",
        )

    db.commit()
    db.refresh(act)
    return _serialize_activity(act)


def delete_faculty_weekly_activity(
    db: Session,
    faculty_account: FacultyAccount,
    activity_id: int,
) -> dict:
    if faculty_account.faculty_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your faculty account is not linked to a faculty supervisor record.",
        )
    act = db.query(WeeklyActivity).filter(WeeklyActivity.id == activity_id).first()
    if act is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Weekly activity not found.")
    if act.faculty_id != faculty_account.faculty_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only delete weekly activities you created.",
        )
    team_id = act.team_id
    title = act.title
    db.delete(act)
    db.add(
        PortalAuditLog(
            actor_role="faculty",
            actor_identifier=faculty_account.username,
            action="WEEKLY_ACTIVITY_DELETED",
            entity_type="weekly_activity",
            entity_id=activity_id,
            team_id=team_id,
            details=f"Deleted activity: {title}",
        )
    )
    db.commit()
    return {"ok": True, "message": f"Deleted weekly activity '{title}'."}


def list_student_weekly_activities(
    db: Session,
    student: Student,
) -> list[WeeklyActivityItem]:
    from app.services.team_service import get_student_team_id

    team_id = get_student_team_id(db, student.id, student.registration_number)
    if team_id is None:
        return []

    rows = (
        _load_activity_query(db)
        .filter(WeeklyActivity.team_id == team_id)
        .order_by(WeeklyActivity.week_number.asc(), WeeklyActivity.due_date.asc())
        .all()
    )
    return [_serialize_activity(r) for r in rows]


def _ensure_student_can_submit(team: Team, student: Student, act: WeeklyActivity) -> None:
    if act.team_id != team.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to update another team's weekly activity.",
        )
    leader_member = next((m for m in team.members if m.is_leader), None)
    is_leader = team.leader_student_id == student.id or (
        leader_member is not None and leader_member.student_id == student.id
    )
    if not is_leader:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the team leader can submit or edit weekly activity progress.",
        )
    if bool(getattr(act, "is_locked", False)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This weekly activity submission has been locked/completed by your faculty guide.",
        )


def update_student_weekly_progress(
    db: Session,
    student: Student,
    activity_id: int,
    payload: WeeklyProgressUpdateRequest,
) -> WeeklyActivityItem:
    from app.services.team_service import get_student_team

    team = get_student_team(db, student.id, student.registration_number)
    if team is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="You are not currently registered in a team.",
        )

    act = _load_activity_query(db).filter(WeeklyActivity.id == activity_id).first()
    if act is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Weekly activity not found.",
        )

    _ensure_student_can_submit(team, student, act)

    entry = WeeklyProgress(
        activity_id=act.id,
        team_id=team.id,
        status=payload.status,
        work_summary=payload.work_summary,
        work_completed=payload.work_completed,
        challenges_faced=payload.challenges_faced,
        github_url=payload.github_url,
        deployment_url=payload.deployment_url,
        submitted_by=student.registration_number,
    )
    db.add(entry)
    db.add(
        PortalAuditLog(
            actor_role="student",
            actor_identifier=student.registration_number,
            action="WEEKLY_ACTIVITY_PROGRESS_UPDATED",
            entity_type="weekly_activity",
            entity_id=act.id,
            team_id=team.id,
            details=f"Status -> {payload.status}",
        )
    )
    db.commit()
    db.expire_all()

    refreshed = _load_activity_query(db).filter(WeeklyActivity.id == act.id).one()
    return _serialize_activity(refreshed)


async def submit_student_weekly_activity_multipart(
    db: Session,
    student: Student,
    activity_id: int,
    progress_description: str,
    work_completed: str,
    challenges_faced: str | None,
    github_url: str | None,
    deployment_url: str | None,
    document_file: UploadFile | None,
    screenshot_file: UploadFile | None,
) -> WeeklyActivityItem:
    from app.services.team_service import get_student_team

    team = get_student_team(db, student.id, student.registration_number)
    if team is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="You are not currently registered in a team.",
        )

    act = _load_activity_query(db).filter(WeeklyActivity.id == activity_id).first()
    if act is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Weekly activity not found.")

    _ensure_student_can_submit(team, student, act)

    desc_clean = " ".join((progress_description or "").strip().split())
    work_clean = " ".join((work_completed or "").strip().split())
    if len(desc_clean) < 3 or len(work_clean) < 3:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Progress description and work completed are required (min 3 characters).",
        )

    entry = WeeklyProgress(
        activity_id=act.id,
        team_id=team.id,
        status="SUBMITTED",
        work_summary=desc_clean,
        work_completed=work_clean,
        challenges_faced=" ".join((challenges_faced or "").strip().split()) or None,
        github_url=(github_url or "").strip() or None,
        deployment_url=(deployment_url or "").strip() or None,
        submitted_by=student.registration_number,
    )
    db.add(entry)
    db.flush()

    for upload, kind in [(document_file, "DOCUMENT"), (screenshot_file, "SCREENSHOT")]:
        if upload is None or not upload.filename:
            continue
        raw = await upload.read()
        if not raw:
            continue
        if len(raw) > _MAX_ATTACHMENT_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"{upload.filename} exceeds the 5 MB limit.",
            )
        ctype = (upload.content_type or "application/octet-stream").lower()
        if ctype not in _ALLOWED_ATTACHMENT_TYPES:
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail=f"Unsupported file type '{ctype}'. Allowed: PDF, Word, JPEG, PNG, WebP.",
            )
        db.add(
            WeeklyActivityAttachment(
                activity_id=act.id,
                progress_id=entry.id,
                team_id=team.id,
                attachment_kind=kind,
                file_name=upload.filename[:255],
                content_type=ctype[:100],
                file_size_bytes=len(raw),
                file_data=raw,
                uploaded_by=student.registration_number,
            )
        )

    act.review_status = "SUBMITTED"
    db.add(
        PortalAuditLog(
            actor_role="student",
            actor_identifier=student.registration_number,
            action="WEEKLY_ACTIVITY_SUBMITTED",
            entity_type="weekly_activity",
            entity_id=act.id,
            team_id=team.id,
            details=f"Week {act.week_number} submitted by leader",
        )
    )
    db.commit()
    db.expire_all()

    refreshed = _load_activity_query(db).filter(WeeklyActivity.id == act.id).one()
    return _serialize_activity(refreshed)


def review_faculty_weekly_activity(
    db: Session,
    faculty_account: FacultyAccount,
    activity_id: int,
    payload: WeeklyActivityReviewRequest,
) -> WeeklyActivityItem:
    if faculty_account.faculty_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your faculty account is not linked to a faculty supervisor record.",
        )

    act = _load_activity_query(db).filter(WeeklyActivity.id == activity_id).first()
    if act is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Weekly activity not found.")

    alloc = (
        db.query(FacultyTeamAllocation)
        .filter(FacultyTeamAllocation.team_id == act.team_id)
        .first()
    )
    if alloc is None or alloc.faculty_id != faculty_account.faculty_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only review weekly activities for your currently assigned teams.",
        )

    cleaned_remarks = " ".join((payload.faculty_remarks or "").strip().split()) or None
    if payload.decision == "REQUEST_REVISION" and (not cleaned_remarks or len(cleaned_remarks) < 3):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Faculty remarks are required when requesting a revision (min 3 characters).",
        )

    now = datetime.now(timezone.utc)
    if payload.decision == "APPROVE":
        new_status = "COMPLETED"
        act.review_status = "APPROVED"
        act.is_locked = bool(payload.lock_submission)
    elif payload.decision == "COMPLETE":
        new_status = "COMPLETED"
        act.review_status = "COMPLETED"
        act.is_locked = True
    else:
        new_status = "REVISION_REQUIRED"
        act.review_status = "REVISION_REQUIRED"
        act.is_locked = False

    act.faculty_remarks = cleaned_remarks
    act.reviewed_by_faculty_id = faculty_account.faculty_id
    act.reviewed_at = now

    latest = sorted(act.progress_entries or [], key=lambda p: p.id)[-1] if act.progress_entries else None
    db.add(
        WeeklyProgress(
            activity_id=act.id,
            team_id=act.team_id,
            status=new_status,
            work_summary=latest.work_summary if latest else None,
            work_completed=getattr(latest, "work_completed", None) if latest else None,
            challenges_faced=getattr(latest, "challenges_faced", None) if latest else None,
            github_url=getattr(latest, "github_url", None) if latest else None,
            deployment_url=getattr(latest, "deployment_url", None) if latest else None,
            faculty_remarks=cleaned_remarks,
            reviewed_by_faculty_id=faculty_account.faculty_id,
            reviewed_at=now,
            submitted_by=f"faculty:{faculty_account.username}",
        )
    )
    db.add(
        PortalAuditLog(
            actor_role="faculty",
            actor_identifier=faculty_account.username,
            action=f"WEEKLY_ACTIVITY_{payload.decision}",
            entity_type="weekly_activity",
            entity_id=act.id,
            team_id=act.team_id,
            details=cleaned_remarks or payload.decision,
        )
    )
    db.commit()
    db.expire_all()

    refreshed = _load_activity_query(db).filter(WeeklyActivity.id == act.id).one()
    return _serialize_activity(refreshed)


def get_admin_weekly_activity_monitoring(
    db: Session,
    academic_year: str | None = None,
    faculty_name: str | None = None,
    team_number: str | None = None,
    section: str | None = None,
    week_number: int | None = None,
    activity_status: str | None = None,
) -> AdminWeeklyActivityMonitoringResponse:
    rows = _load_activity_query(db).order_by(WeeklyActivity.week_number.desc(), WeeklyActivity.due_date.asc()).all()

    filtered: list[WeeklyActivityItem] = []
    for r in rows:
        item = _serialize_activity(r)
        if academic_year and academic_year.strip() and item.academic_year.lower() != academic_year.strip().lower():
            continue
        if faculty_name and faculty_name.strip() and (item.faculty_name or "").lower() != faculty_name.strip().lower():
            continue
        if team_number and team_number.strip() and team_number.strip().upper() not in item.team_number.upper():
            continue
        if section and section.strip():
            sec_t = section.strip().upper()
            members = r.team.members if r.team else []
            if not any((m.section or "").upper() == sec_t for m in members):
                continue
        if week_number is not None and item.week_number != week_number:
            continue
        if activity_status and activity_status.strip() and item.current_status != activity_status.strip().upper():
            continue
        filtered.append(item)

    total = len(filtered)
    completed = sum(1 for i in filtered if i.current_status == "COMPLETED")
    submissions = sum(
        1 for i in filtered if i.current_status in ("SUBMITTED", "UNDER_REVIEW", "COMPLETED", "REVISION_REQUIRED")
    )
    pending = sum(1 for i in filtered if i.current_status in ("NOT_STARTED", "IN_PROGRESS", "SUBMITTED", "UNDER_REVIEW"))
    overdue = sum(1 for i in filtered if i.is_overdue)
    rev_req = sum(1 for i in filtered if i.current_status == "REVISION_REQUIRED")
    pct = round((completed / total) * 100, 1) if total else 0.0

    return AdminWeeklyActivityMonitoringResponse(
        total_activities_assigned=total,
        total_submissions=submissions,
        completed_activities=completed,
        pending_activities=pending,
        overdue_activities=overdue,
        revision_required_activities=rev_req,
        completion_percentage=pct,
        activities=filtered,
    )
