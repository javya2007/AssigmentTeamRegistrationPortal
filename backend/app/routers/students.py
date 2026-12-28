from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.config import get_settings
from app.database import get_db
from app.dependencies import get_current_student
from app.models import FacultyVisit, Student, TeamMember, WeeklyActivityAttachment
from app.rate_limit import rate_limit
from app.schemas import (
    FacultyVisitItem,
    ProjectTitleSubmitRequest,
    ProjectTitleSummary,
    StudentMyTeamStatusResponse,
    StudentProfileResponse,
    TeamContactUpdateRequest,
    TeamMemberInput,
    TeamResponse,
    TeamReviewsSummaryResponse,
    VerifyMemberRequest,
    VerifyMemberResponse,
    WeeklyActivityItem,
    WeeklyProgressUpdateRequest,
)
from app.services.project_title_service import (
    get_student_project_title_summary,
    submit_student_project_title,
)
from app.services.weekly_activity_service import (
    list_student_weekly_activities,
    submit_student_weekly_activity_multipart,
    update_student_weekly_progress,
)
from app.services.faculty_visit_service import get_student_team_visits
from app.services.project_review_service import list_student_team_reviews
from app.services.team_service import (
    add_member_to_existing_team,
    get_student_team,
    serialize_team,
    update_team_member_contact,
    verify_member_eligibility,
)
from app.services.validation import format_cgpa_display, resolve_student_group_display

settings = get_settings()
router = APIRouter(prefix="/api/student", tags=["Student"])


@router.get(
    "/me",
    response_model=StudentProfileResponse,
    dependencies=[
        Depends(
            rate_limit(
                "general_read",
                settings.RATE_LIMIT_GENERAL_USER_PER_MIN,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def get_my_profile(
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    membership = (
        db.query(TeamMember)
        .options(joinedload(TeamMember.team))
        .filter(
            (TeamMember.student_id == student.id)
            | (
                func.upper(func.trim(TeamMember.registration_number))
                == student.registration_number
            )
        )
        .first()
    )
    group_name = resolve_student_group_display(student.group_name, student.section)

    return StudentProfileResponse(
        id=student.id,
        registration_number=student.registration_number,
        name=student.name,
        is_password_set=student.is_password_set,
        gender=student.gender,
        mobile_number=student.mobile_number,
        email=student.email,
        cgpa=float(student.cgpa) if student.cgpa is not None else None,
        cgpa_display=format_cgpa_display(student.cgpa),
        branch=student.branch or "CSE",
        year=student.year or "III Year",
        section=student.section,
        group_name=group_name,
        has_submitted_team=membership is not None,
        team_number=membership.team.team_number if membership else None,
        is_team_leader=membership.is_leader if membership else False,
    )


@router.get(
    "/my-team",
    response_model=StudentMyTeamStatusResponse,
    dependencies=[
        Depends(
            rate_limit(
                "general_read",
                settings.RATE_LIMIT_GENERAL_USER_PER_MIN,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def get_my_team_status(
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    team = get_student_team(db, student.id, student.registration_number)
    if team is None:
        return StudentMyTeamStatusResponse(registered=False, is_leader=False, team=None)
    serialized = serialize_team(team)
    is_leader = any(
        m.registration_number == student.registration_number and m.is_leader
        for m in serialized.members
    )
    return StudentMyTeamStatusResponse(
        registered=True,
        is_leader=is_leader,
        team=serialized,
    )


@router.get(
    "/my-team/status",
    response_model=StudentMyTeamStatusResponse,
    dependencies=[
        Depends(
            rate_limit(
                "general_read",
                settings.RATE_LIMIT_GENERAL_USER_PER_MIN,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def get_my_team_approval_status(
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    return get_my_team_status(student=student, db=db)


@router.put(
    "/my-team/contact",
    response_model=TeamResponse,
    dependencies=[
        Depends(
            rate_limit(
                "general_write",
                settings.RATE_LIMIT_GENERAL_USER_PER_MIN,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def update_my_team_contact(
    payload: TeamContactUpdateRequest,
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    return update_team_member_contact(db=db, student=student, payload=payload)


@router.post(
    "/my-team/verify-member",
    response_model=VerifyMemberResponse,
    dependencies=[
        Depends(
            rate_limit(
                "student_lookup",
                settings.RATE_LIMIT_LOOKUP_PER_MIN,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def verify_my_team_member(
    payload: VerifyMemberRequest,
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    team = get_student_team(db, student.id, student.registration_number)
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
            detail="Only the team leader can verify and add new members.",
        )
    if int(team.team_size or 0) >= 4:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Team has already reached the maximum permitted size of 4 members.",
        )
    return verify_member_eligibility(db, student, payload)


@router.post(
    "/my-team/members",
    response_model=TeamResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[
        Depends(
            rate_limit(
                "general_write",
                settings.RATE_LIMIT_GENERAL_USER_PER_MIN,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def add_my_team_member(
    payload: TeamMemberInput,
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    return add_member_to_existing_team(db, student, payload)


@router.get(
    "/my-team/project-title",
    response_model=ProjectTitleSummary,
    dependencies=[
        Depends(
            rate_limit(
                "general_read",
                settings.RATE_LIMIT_GENERAL_USER_PER_MIN,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def get_my_project_title(
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    return get_student_project_title_summary(db=db, student=student)


@router.post(
    "/my-team/project-title",
    response_model=ProjectTitleSummary,
    dependencies=[
        Depends(
            rate_limit(
                "general_write",
                settings.RATE_LIMIT_GENERAL_USER_PER_MIN,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def submit_my_project_title(
    payload: ProjectTitleSubmitRequest,
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    return submit_student_project_title(db=db, student=student, payload=payload)


@router.get(
    "/my-team/weekly-activities",
    response_model=list[WeeklyActivityItem],
    dependencies=[
        Depends(
            rate_limit(
                "general_read",
                settings.RATE_LIMIT_GENERAL_USER_PER_MIN,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def get_my_weekly_activities(
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    return list_student_weekly_activities(db=db, student=student)


@router.post(
    "/my-team/weekly-activities/{activity_id}/progress",
    response_model=WeeklyActivityItem,
    dependencies=[
        Depends(
            rate_limit(
                "general_write",
                settings.RATE_LIMIT_GENERAL_USER_PER_MIN,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def update_my_weekly_progress(
    activity_id: int,
    payload: WeeklyProgressUpdateRequest,
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    return update_student_weekly_progress(
        db=db, student=student, activity_id=activity_id, payload=payload
    )


@router.post(
    "/my-team/weekly-activities/{activity_id}/submit",
    response_model=WeeklyActivityItem,
    dependencies=[
        Depends(
            rate_limit(
                "general_write",
                settings.RATE_LIMIT_GENERAL_USER_PER_MIN,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
async def submit_my_weekly_activity(
    activity_id: int,
    progress_description: str = Form(...),
    work_completed: str = Form(...),
    challenges_faced: str | None = Form(default=None),
    github_url: str | None = Form(default=None),
    deployment_url: str | None = Form(default=None),
    document: UploadFile | None = File(default=None),
    screenshot: UploadFile | None = File(default=None),
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    return await submit_student_weekly_activity_multipart(
        db=db,
        student=student,
        activity_id=activity_id,
        progress_description=progress_description,
        work_completed=work_completed,
        challenges_faced=challenges_faced,
        github_url=github_url,
        deployment_url=deployment_url,
        document_file=document,
        screenshot_file=screenshot,
    )


@router.get(
    "/my-team/weekly-activities/attachments/{attachment_id}",
    dependencies=[
        Depends(
            rate_limit(
                "general_read",
                settings.RATE_LIMIT_GENERAL_USER_PER_MIN,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def download_my_weekly_attachment(
    attachment_id: int,
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    team = get_student_team(db, student.id)
    if team is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found.")
    att = db.query(WeeklyActivityAttachment).filter(WeeklyActivityAttachment.id == attachment_id).first()
    if att is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found.")
    if att.team_id != team.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission denied.")
    return Response(
        content=att.file_data,
        media_type=att.content_type,
        headers={"Content-Disposition": f'inline; filename="{att.file_name}"', "X-Content-Type-Options": "nosniff"},
    )


@router.get(
    "/my-team/visits",
    response_model=list[FacultyVisitItem],
    dependencies=[
        Depends(
            rate_limit(
                "general_read",
                settings.RATE_LIMIT_GENERAL_USER_PER_MIN,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def get_my_team_visits(
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    return get_student_team_visits(db=db, student=student)


@router.get(
    "/my-team/visits/{visit_id}/photo",
    dependencies=[
        Depends(
            rate_limit(
                "general_read",
                settings.RATE_LIMIT_GENERAL_USER_PER_MIN,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def get_my_team_visit_photo(
    visit_id: int,
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    team = get_student_team(db, student.id)
    if team is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found.")
    visit = db.query(FacultyVisit).filter(FacultyVisit.id == visit_id).first()
    if visit is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Visit record not found.")
    if visit.team_id != team.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view another team's visit photograph.",
        )
    return Response(
        content=visit.image_data,
        media_type=visit.content_type,
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=300"},
    )


@router.get(
    "/my-team/reviews",
    response_model=TeamReviewsSummaryResponse,
    dependencies=[
        Depends(
            rate_limit(
                "general_read",
                settings.RATE_LIMIT_GENERAL_USER_PER_MIN,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def get_my_team_reviews(
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    return list_student_team_reviews(db, student)
