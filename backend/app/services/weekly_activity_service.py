from __future__ import annotations

from datetime import date, datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models import (
    FacultyAccount,
    FacultyTeamAllocation,
    Student,
    Team,
    WeeklyActivity,
    WeeklyProgress,
)
from app.schemas import (
    FacultyWeeklyActivitiesResponse,
    WeeklyActivityCreateRequest,
    WeeklyActivityItem,
    WeeklyActivityUpdateRequest,
    WeeklyProgressEntryItem,
    WeeklyProgressUpdateRequest,
)
from app.services.validation import resolve_team_academic_year


def _serialize_activity(act: WeeklyActivity) -> WeeklyActivityItem:
    team_num = act.team.team_number if act.team else f"TEAM-{act.team_id}"
    acad_year, _, _ = resolve_team_academic_year(team_num)
    entries = sorted(act.progress_entries or [], key=lambda p: p.id)
    latest = entries[-1] if entries else None
    current_status = latest.status if latest else "NOT_STARTED"
    today = datetime.now(timezone.utc).date()
    is_overdue = current_status != "COMPLETED" and act.due_date < today

    history = [
        WeeklyProgressEntryItem(
            id=p.id,
            status=p.status,
            work_summary=p.work_summary,
            submitted_by=p.submitted_by,
            submitted_at=p.submitted_at,
        )
        for p in reversed(entries)
    ]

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
        start_date=act.start_date,
        due_date=act.due_date,
        current_status=current_status,
        work_summary=latest.work_summary if latest else None,
        submitted_by=latest.submitted_by if latest else None,
        submitted_at=latest.submitted_at if latest else None,
        is_overdue=is_overdue,
        created_at=act.created_at,
        updated_at=act.updated_at,
        progress_history=history,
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

    rows = (
        db.query(WeeklyActivity)
        .options(
            joinedload(WeeklyActivity.team),
            joinedload(WeeklyActivity.faculty),
            selectinload(WeeklyActivity.progress_entries),
        )
        .filter(WeeklyActivity.faculty_id == faculty_account.faculty_id)
        .order_by(WeeklyActivity.week_number.desc(), WeeklyActivity.due_date.asc())
        .all()
    )

    items = [_serialize_activity(r) for r in rows]
    if academic_year and academic_year.strip() and academic_year.strip().lower() != "all years":
        target = academic_year.strip().lower()
        items = [i for i in items if i.academic_year.lower() == target]

    completed = sum(1 for i in items if i.current_status == "COMPLETED")
    in_progress = sum(1 for i in items if i.current_status == "IN_PROGRESS")
    not_started = sum(1 for i in items if i.current_status == "NOT_STARTED")
    overdue = sum(1 for i in items if i.is_overdue)

    return FacultyWeeklyActivitiesResponse(
        total_activities=len(items),
        completed_count=completed,
        in_progress_count=in_progress,
        not_started_count=not_started,
        overdue_count=overdue,
        activities=items,
    )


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

    team = db.query(Team).filter(Team.id == payload.team_id).first()
    if team is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found.")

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

    act = WeeklyActivity(
        faculty_id=faculty_account.faculty_id,
        team_id=team.id,
        week_number=payload.week_number,
        title=payload.title,
        description=payload.description,
        expected_work=payload.expected_work,
        start_date=payload.start_date,
        due_date=payload.due_date,
    )
    db.add(act)
    db.commit()

    refreshed = (
        db.query(WeeklyActivity)
        .options(
            joinedload(WeeklyActivity.team),
            joinedload(WeeklyActivity.faculty),
            selectinload(WeeklyActivity.progress_entries),
        )
        .filter(WeeklyActivity.id == act.id)
        .one()
    )
    return _serialize_activity(refreshed)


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

    act = (
        db.query(WeeklyActivity)
        .options(
            joinedload(WeeklyActivity.team),
            joinedload(WeeklyActivity.faculty),
            selectinload(WeeklyActivity.progress_entries),
        )
        .filter(WeeklyActivity.id == activity_id)
        .first()
    )
    if act is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Weekly activity not found."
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


def list_student_weekly_activities(
    db: Session,
    student: Student,
) -> list[WeeklyActivityItem]:
    from app.services.team_service import get_student_team

    team = get_student_team(db, student.id)
    if team is None:
        return []

    rows = (
        db.query(WeeklyActivity)
        .options(
            joinedload(WeeklyActivity.team),
            joinedload(WeeklyActivity.faculty),
            selectinload(WeeklyActivity.progress_entries),
        )
        .filter(WeeklyActivity.team_id == team.id)
        .order_by(WeeklyActivity.week_number.asc(), WeeklyActivity.due_date.asc())
        .all()
    )
    return [_serialize_activity(r) for r in rows]


def update_student_weekly_progress(
    db: Session,
    student: Student,
    activity_id: int,
    payload: WeeklyProgressUpdateRequest,
) -> WeeklyActivityItem:
    from app.services.team_service import get_student_team

    team = get_student_team(db, student.id)
    if team is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="You are not currently registered in a team.",
        )

    leader_member = next((m for m in team.members if m.is_leader), None)
    is_leader = team.leader_student_id == student.id or (
        leader_member is not None and leader_member.student_id == student.id
    )
    if not is_leader:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the team leader can update weekly activity progress.",
        )

    act = (
        db.query(WeeklyActivity)
        .options(
            joinedload(WeeklyActivity.team),
            joinedload(WeeklyActivity.faculty),
            selectinload(WeeklyActivity.progress_entries),
        )
        .filter(WeeklyActivity.id == activity_id)
        .first()
    )
    if act is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Weekly activity not found."
        )
    if act.team_id != team.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot modify another team's weekly activity progress.",
        )

    entry = WeeklyProgress(
        activity_id=act.id,
        team_id=team.id,
        status=payload.status,
        work_summary=payload.work_summary,
        submitted_by=student.registration_number,
    )
    db.add(entry)
    db.commit()

    refreshed = (
        db.query(WeeklyActivity)
        .options(
            joinedload(WeeklyActivity.team),
            joinedload(WeeklyActivity.faculty),
            selectinload(WeeklyActivity.progress_entries),
        )
        .populate_existing()
        .filter(WeeklyActivity.id == act.id)
        .one()
    )
    return _serialize_activity(refreshed)
