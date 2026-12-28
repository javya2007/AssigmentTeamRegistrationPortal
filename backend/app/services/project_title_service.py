from __future__ import annotations

from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.cache import cache_delete
from app.models import (
    FacultyAccount,
    FacultyTeamAllocation,
    ProjectTitleSubmission,
    Student,
    Team,
    TeamEvaluation,
)
from app.schemas import (
    ProjectTitleRejectRequest,
    ProjectTitleSubmissionItem,
    ProjectTitleSubmitRequest,
    ProjectTitleSummary,
)
from app.services.email_service import dispatch_project_title_review_emails_background


def build_project_title_summary(
    submissions: list[ProjectTitleSubmission] | None,
    current_allocation_version: int | None = None,
) -> ProjectTitleSummary:
    ordered = sorted(submissions or [], key=lambda s: s.version)
    history = [
        ProjectTitleSubmissionItem(
            id=item.id,
            version=item.version,
            title=item.title,
            description=item.description,
            status=item.status,
            submitted_by=item.submitted_by,
            submitted_at=item.submitted_at,
            reviewed_by_faculty_id=item.reviewed_by_faculty_id,
            reviewed_by_faculty_name=(
                item.reviewed_by_faculty.name if item.reviewed_by_faculty else None
            ),
            reviewed_at=item.reviewed_at,
            rejection_reason=item.rejection_reason,
            faculty_suggestions=item.faculty_suggestions,
            updated_at=item.updated_at,
        )
        for item in reversed(ordered)
    ]

    active_ordered = (
        [
            s
            for s in ordered
            if int(getattr(s, "allocation_version", 1) or 1) == int(current_allocation_version)
        ]
        if current_allocation_version is not None
        else ordered
    )
    if not active_ordered:
        return ProjectTitleSummary(status="NOT_SUBMITTED", history=history)

    latest = active_ordered[-1]
    return ProjectTitleSummary(
        status=latest.status,
        current_title=latest.title,
        description=latest.description,
        submitted_by=latest.submitted_by,
        submitted_at=latest.submitted_at,
        updated_at=latest.updated_at,
        reviewed_at=latest.reviewed_at,
        reviewed_by_faculty_id=latest.reviewed_by_faculty_id,
        reviewed_by_faculty_name=(
            latest.reviewed_by_faculty.name if latest.reviewed_by_faculty else None
        ),
        rejection_reason=latest.rejection_reason,
        faculty_suggestions=latest.faculty_suggestions,
        version=latest.version,
        history=history,
    )


def get_student_project_title_summary(db: Session, student: Student) -> ProjectTitleSummary:
    from app.services.team_service import get_student_team

    team = get_student_team(db, student.id)
    if team is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="You are not currently registered in a team.",
        )
    subs = (
        db.query(ProjectTitleSubmission)
        .options(joinedload(ProjectTitleSubmission.reviewed_by_faculty))
        .filter(ProjectTitleSubmission.team_id == team.id)
        .order_by(ProjectTitleSubmission.version.asc())
        .all()
    )
    return build_project_title_summary(
        subs, current_allocation_version=int(getattr(team, "allocation_version", 1) or 1)
    )


def submit_student_project_title(
    db: Session,
    student: Student,
    payload: ProjectTitleSubmitRequest,
) -> ProjectTitleSummary:
    from app.services.team_service import get_student_team

    team = get_student_team(db, student.id)
    if team is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="You are not currently registered in a team.",
        )

    alloc = (
        db.query(FacultyTeamAllocation)
        .filter(FacultyTeamAllocation.team_id == team.id)
        .first()
    )
    if alloc is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Faculty approval is mandatory. Please select a faculty guide and wait for approval before submitting your project title.",
        )

    approval_status = (getattr(team, "approval_status", "PENDING") or "PENDING").upper()
    if approval_status != "APPROVED":
        if approval_status == "REJECTED":
            detail = "Your selected faculty rejected your team. Choose another available faculty guide and wait for approval before submitting a project title."
        elif approval_status == "NOT_SELECTED":
            detail = "Your team does not have an active faculty allocation. Select a faculty guide and wait for approval before submitting a project title."
        else:
            detail = "Your team must be approved by your selected faculty guide before you can submit or update your project title."
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=detail,
        )

    leader_member = next((m for m in team.members if m.is_leader), None)
    is_leader = team.leader_student_id == student.id or (
        leader_member is not None and leader_member.student_id == student.id
    )
    if not is_leader:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the team leader can submit or revise the project title.",
        )

    current_alloc_version = int(getattr(team, "allocation_version", 1) or 1)
    all_subs = (
        db.query(ProjectTitleSubmission)
        .options(joinedload(ProjectTitleSubmission.reviewed_by_faculty))
        .filter(ProjectTitleSubmission.team_id == team.id)
        .order_by(ProjectTitleSubmission.version.asc())
        .all()
    )
    active_existing = [
        s for s in all_subs if int(getattr(s, "allocation_version", 1) or 1) == current_alloc_version
    ]
    next_version = (all_subs[-1].version + 1) if all_subs else 1
    if active_existing:
        latest = active_existing[-1]
        if latest.status in ("PENDING_REVIEW", "RESUBMITTED"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Your current project title submission is already awaiting faculty review.",
            )
        if latest.status == "APPROVED":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Your project title has already been approved.",
            )
        next_status = "RESUBMITTED"
    else:
        next_status = "PENDING_REVIEW"

    sub = ProjectTitleSubmission(
        team_id=team.id,
        version=next_version,
        allocation_version=current_alloc_version,
        title=payload.title,
        description=payload.description,
        status=next_status,
        submitted_by=student.registration_number,
    )
    db.add(sub)
    db.commit()
    cache_delete("admin:stats:v2", "faculty:dashboard:v1")
    return get_student_project_title_summary(db, student)


def review_faculty_project_title(
    db: Session,
    faculty_account: FacultyAccount,
    team_id: int,
    *,
    approve: bool,
    reject_payload: ProjectTitleRejectRequest | None = None,
) -> ProjectTitleSummary:
    if faculty_account.faculty_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your faculty account is not linked to a faculty supervisor record.",
        )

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
        db.query(FacultyTeamAllocation)
        .filter(FacultyTeamAllocation.team_id == team.id)
        .first()
    )
    if alloc is None or alloc.faculty_id != faculty_account.faculty_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only review project titles for teams assigned to you.",
        )

    subs = (
        db.query(ProjectTitleSubmission)
        .options(joinedload(ProjectTitleSubmission.reviewed_by_faculty))
        .filter(ProjectTitleSubmission.team_id == team.id)
        .order_by(ProjectTitleSubmission.version.asc())
        .all()
    )
    if not subs:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This team has not submitted a project title yet.",
        )

    latest = subs[-1]
    if latest.status not in ("PENDING_REVIEW", "RESUBMITTED"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Project title version {latest.version} has already been {latest.status.lower()}.",
        )

    now = datetime.now(timezone.utc)
    latest.reviewed_by_faculty_id = faculty_account.faculty_id
    latest.reviewed_at = now

    if approve:
        latest.status = "APPROVED"
        latest.rejection_reason = None
        latest.faculty_suggestions = None
        ev = db.query(TeamEvaluation).filter(TeamEvaluation.team_id == team.id).first()
        if ev is not None:
            ev.project_title = latest.title
        else:
            db.add(
                TeamEvaluation(
                    team_id=team.id,
                    faculty_id=faculty_account.faculty_id,
                    project_title=latest.title,
                    assignment_status="SUBMITTED",
                )
            )
    else:
        if reject_payload is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Rejection reason and faculty suggestions are required.",
            )
        latest.status = "REJECTED"
        latest.rejection_reason = reject_payload.rejection_reason
        latest.faculty_suggestions = reject_payload.faculty_suggestions

    db.commit()
    cache_delete("admin:stats:v2", "faculty:dashboard:v1")

    try:
        dispatch_project_title_review_emails_background(
            team.id,
            faculty_account.faculty_name,
            latest.title,
            latest.status,
            latest.rejection_reason,
            latest.faculty_suggestions,
        )
    except Exception:
        pass

    refreshed = (
        db.query(ProjectTitleSubmission)
        .options(joinedload(ProjectTitleSubmission.reviewed_by_faculty))
        .populate_existing()
        .filter(ProjectTitleSubmission.team_id == team.id)
        .order_by(ProjectTitleSubmission.version.asc())
        .all()
    )
    return build_project_title_summary(refreshed)
