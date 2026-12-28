from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.models import (
    FacultyAccount,
    FacultyTeamAllocation,
    PortalAuditLog,
    ProjectReview,
    ProjectTitleSubmission,
    Student,
    Team,
)
from app.schemas import (
    ProjectReviewCreateRequest,
    ProjectReviewItem,
    TeamReviewsSummaryResponse,
)
from app.services.team_service import get_student_team


def _serialize_review(rev: ProjectReview) -> ProjectReviewItem:
    return ProjectReviewItem(
        id=rev.id,
        team_id=rev.team_id,
        team_number=rev.team.team_number if rev.team else f"Team #{rev.team_id}",
        faculty_id=rev.faculty_id,
        faculty_name=rev.faculty.name if rev.faculty else f"Faculty #{rev.faculty_id}",
        project_title=rev.project_title,
        review_stage=rev.review_stage,
        review_number=rev.review_number,
        review_date=rev.review_date,
        review_status=rev.review_status,
        faculty_remarks=rev.faculty_remarks,
        progress_percentage=rev.progress_percentage,
        next_review_date=rev.next_review_date,
        created_at=rev.created_at,
    )


def _build_team_reviews_summary(db: Session, team_id: int) -> TeamReviewsSummaryResponse:
    rows = (
        db.query(ProjectReview)
        .options(joinedload(ProjectReview.team), joinedload(ProjectReview.faculty))
        .filter(ProjectReview.team_id == team_id)
        .order_by(ProjectReview.review_number.asc(), ProjectReview.id.asc())
        .all()
    )
    items = [_serialize_review(r) for r in rows]
    latest_pct = items[-1].progress_percentage if items else 0
    return TeamReviewsSummaryResponse(
        latest_progress_percentage=latest_pct,
        total_reviews=len(items),
        reviews=items,
    )


def list_faculty_team_reviews(
    db: Session, faculty_account: FacultyAccount, team_id: int
) -> TeamReviewsSummaryResponse:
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
            detail="You can only view reviews for teams assigned to you.",
        )
    return _build_team_reviews_summary(db, team_id)


def create_faculty_project_review(
    db: Session,
    faculty_account: FacultyAccount,
    team_id: int,
    payload: ProjectReviewCreateRequest,
) -> ProjectReviewItem:
    if faculty_account.faculty_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your faculty account is not linked to a faculty supervisor record.",
        )
    team = db.query(Team).filter(Team.id == team_id).first()
    if team is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found.")

    alloc = (
        db.query(FacultyTeamAllocation)
        .filter(
            FacultyTeamAllocation.team_id == team.id,
            FacultyTeamAllocation.faculty_id == faculty_account.faculty_id,
        )
        .first()
    )
    if alloc is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only submit reviews for teams assigned to you.",
        )

    latest_title = (
        db.query(ProjectTitleSubmission)
        .filter(ProjectTitleSubmission.team_id == team.id)
        .order_by(ProjectTitleSubmission.version.desc(), ProjectTitleSubmission.id.desc())
        .first()
    )
    resolved_title = latest_title.title if latest_title else "Project Title Pending"

    existing_count = (
        db.query(func.count(ProjectReview.id))
        .filter(ProjectReview.team_id == team.id)
        .scalar()
        or 0
    )

    rev = ProjectReview(
        team_id=team.id,
        faculty_id=faculty_account.faculty_id,
        project_title=resolved_title,
        review_stage=payload.review_stage,
        review_number=int(existing_count) + 1,
        review_date=payload.review_date,
        review_status=payload.review_status,
        faculty_remarks=payload.faculty_remarks,
        progress_percentage=payload.progress_percentage,
        next_review_date=payload.next_review_date,
    )
    db.add(rev)
    db.flush()

    db.add(
        PortalAuditLog(
            actor_role="faculty",
            actor_identifier=faculty_account.username,
            action="PROJECT_REVIEW_SUBMITTED",
            entity_type="project_review",
            entity_id=rev.id,
            team_id=team.id,
            details=(
                f"{payload.review_stage} ({payload.review_status}, "
                f"{payload.progress_percentage}%): {payload.faculty_remarks[:120]}"
            ),
        )
    )
    db.commit()
    db.refresh(rev)

    loaded = (
        db.query(ProjectReview)
        .options(joinedload(ProjectReview.team), joinedload(ProjectReview.faculty))
        .filter(ProjectReview.id == rev.id)
        .one()
    )
    return _serialize_review(loaded)


def list_student_team_reviews(db: Session, student: Student) -> TeamReviewsSummaryResponse:
    team = get_student_team(db, student.id, student.registration_number)
    if team is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No registered team found for your account.",
        )
    return _build_team_reviews_summary(db, team.id)
