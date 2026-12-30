from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.dependencies import get_current_faculty, get_current_faculty_ready
from app.models import FacultyAccount, WeeklyActivity, WeeklyActivityAttachment
from app.rate_limit import rate_limit
from app.routers.auth import (
    faculty_change_password as auth_faculty_change_password,
    faculty_login as auth_faculty_login,
)
from app.schemas import (
    AuthUserResponse,
    FacultyAccountItem,
    FacultyAllocatedTeamItem,
    FacultyChangePasswordRequest,
    FacultyClearAssignedTeamsRequest,
    FacultyClearAssignedTeamsResponse,
    FacultyFinalAcceptanceResponse,
    FacultyLoginRequest,
    FacultyMeetingVerifyRequest,
    FacultyMeetingVerifyResponse,
    FacultyPortalDashboardResponse,
    FacultyVisitItem,
    FacultyVisitsResponse,
    FacultyWeeklyActivitiesResponse,
    ProjectReviewCreateRequest,
    ProjectReviewItem,
    ProjectTitleRejectRequest,
    ProjectTitleSummary,
    TeamApprovalDecisionResponse,
    TeamEvaluationItem,
    TeamEvaluationUpdateRequest,
    TeamRejectRequest,
    TeamReviewsSummaryResponse,
    WeeklyActivityCreateRequest,
    WeeklyActivityItem,
    WeeklyActivityReviewRequest,
    WeeklyActivityUpdateRequest,
)
from app.services.faculty_service import (
    clear_faculty_assigned_teams,
    decide_faculty_team_approval,
    final_accept_faculty_teams,
    get_faculty_assigned_team_detail,
    get_faculty_details,
    get_faculty_portal_dashboard,
    serialize_faculty_account,
    upsert_faculty_team_evaluation,
    verify_faculty_team_meeting,
)
from app.services.project_review_service import (
    create_faculty_project_review,
    list_faculty_team_reviews,
)
from app.services.project_title_service import review_faculty_project_title
from app.services.weekly_activity_service import (
    create_faculty_weekly_activities_bulk,
    create_faculty_weekly_activity,
    delete_faculty_weekly_activity,
    list_faculty_weekly_activities,
    review_faculty_weekly_activity,
    update_faculty_weekly_activity,
)
from app.services.faculty_visit_service import (
    get_faculty_visits_summary,
    upload_faculty_visit_photo,
)
from app.models import FacultyVisit

settings = get_settings()
router = APIRouter(prefix="/api/faculty", tags=["Faculty Portal"])


@router.post(
    "/login",
    dependencies=[
        Depends(
            rate_limit(
                "faculty_login",
                settings.RATE_LIMIT_ADMIN_LOGIN_PER_MIN,
                60,
                key_by="ip",
            )
        )
    ],
)
def faculty_portal_login(
    payload: FacultyLoginRequest,
    response: Response,
    db: Session = Depends(get_db),
):
    return auth_faculty_login(payload=payload, response=response, db=db)


@router.get(
    "/me",
    response_model=FacultyAccountItem,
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
def get_my_faculty_account(
    faculty_account: FacultyAccount = Depends(get_current_faculty),
):
    return serialize_faculty_account(faculty_account)


@router.get(
    "/profile",
    response_model=FacultyAccountItem,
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
def get_faculty_profile(
    faculty_account: FacultyAccount = Depends(get_current_faculty),
):
    return serialize_faculty_account(faculty_account)


@router.post(
    "/change-password",
    response_model=AuthUserResponse,
    dependencies=[
        Depends(
            rate_limit(
                "faculty_change_password",
                10,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def faculty_portal_change_password(
    payload: FacultyChangePasswordRequest,
    faculty_account: FacultyAccount = Depends(get_current_faculty),
    db: Session = Depends(get_db),
):
    return auth_faculty_change_password(
        payload=payload, faculty_account=faculty_account, db=db
    )


@router.get(
    "/dashboard",
    response_model=FacultyPortalDashboardResponse,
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
def get_faculty_dashboard(
    faculty_account: FacultyAccount = Depends(get_current_faculty_ready),
    db: Session = Depends(get_db),
):
    return get_faculty_portal_dashboard(db, faculty_account)


@router.get(
    "/my-teams",
    response_model=list[FacultyAllocatedTeamItem],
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
def get_faculty_my_teams(
    approval_status: str | None = Query(default=None),
    academic_year: str | None = Query(default=None),
    faculty_account: FacultyAccount = Depends(get_current_faculty_ready),
    db: Session = Depends(get_db),
):
    if faculty_account.faculty_id is None:
        return []
    teams = get_faculty_details(db, faculty_account.faculty_id).assigned_teams
    if approval_status and approval_status.strip().upper() in ("PENDING", "APPROVED", "REJECTED"):
        target = approval_status.strip().upper()
        teams = [t for t in teams if (t.approval_status or "PENDING") == target]
    if academic_year and academic_year.strip() and academic_year.strip().lower() != "all years":
        target_year = academic_year.strip().lower()
        teams = [
            t
            for t in teams
            if (t.academic_year or "Unclassified").strip().lower() == target_year
        ]
    return teams


@router.get(
    "/my-teams/{team_id}",
    response_model=FacultyAllocatedTeamItem,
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
def get_faculty_my_team_detail(
    team_id: int,
    faculty_account: FacultyAccount = Depends(get_current_faculty_ready),
    db: Session = Depends(get_db),
):
    return get_faculty_assigned_team_detail(db, faculty_account, team_id)


@router.post(
    "/my-teams/{team_id}/approve",
    response_model=TeamApprovalDecisionResponse,
    dependencies=[
        Depends(
            rate_limit(
                "faculty_approval_write",
                30,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def approve_faculty_team(
    team_id: int,
    faculty_account: FacultyAccount = Depends(get_current_faculty_ready),
    db: Session = Depends(get_db),
):
    return decide_faculty_team_approval(db, faculty_account, team_id, approve=True)


@router.post(
    "/my-teams/final-accept",
    response_model=FacultyFinalAcceptanceResponse,
    dependencies=[
        Depends(
            rate_limit(
                "faculty_approval_write",
                30,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def final_accept_my_teams(
    academic_year: str | None = Query(default=None),
    faculty_account: FacultyAccount = Depends(get_current_faculty_ready),
    db: Session = Depends(get_db),
):
    return final_accept_faculty_teams(db, faculty_account, academic_year=academic_year)


@router.post(
    "/my-teams/{team_id}/title/approve",
    response_model=ProjectTitleSummary,
    dependencies=[
        Depends(
            rate_limit(
                "faculty_approval_write",
                30,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def approve_faculty_team_title(
    team_id: int,
    faculty_account: FacultyAccount = Depends(get_current_faculty_ready),
    db: Session = Depends(get_db),
):
    return review_faculty_project_title(
        db, faculty_account, team_id, approve=True
    )


@router.post(
    "/my-teams/{team_id}/title/reject",
    response_model=ProjectTitleSummary,
    dependencies=[
        Depends(
            rate_limit(
                "faculty_approval_write",
                30,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def reject_faculty_team_title(
    team_id: int,
    payload: ProjectTitleRejectRequest,
    faculty_account: FacultyAccount = Depends(get_current_faculty_ready),
    db: Session = Depends(get_db),
):
    return review_faculty_project_title(
        db, faculty_account, team_id, approve=False, reject_payload=payload
    )


@router.post(
    "/my-teams/clear-all",
    response_model=FacultyClearAssignedTeamsResponse,
    dependencies=[
        Depends(
            rate_limit(
                "faculty_approval_write",
                10,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def clear_all_my_faculty_teams(
    payload: FacultyClearAssignedTeamsRequest,
    faculty_account: FacultyAccount = Depends(get_current_faculty_ready),
    db: Session = Depends(get_db),
):
    return clear_faculty_assigned_teams(db, faculty_account, payload)


@router.get(
    "/weekly-activities",
    response_model=FacultyWeeklyActivitiesResponse,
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
def get_faculty_weekly_activities(
    academic_year: str | None = Query(default=None),
    faculty_account: FacultyAccount = Depends(get_current_faculty_ready),
    db: Session = Depends(get_db),
):
    return list_faculty_weekly_activities(db, faculty_account, academic_year=academic_year)


@router.post(
    "/weekly-activities",
    response_model=WeeklyActivityItem,
    status_code=201,
    dependencies=[
        Depends(
            rate_limit(
                "faculty_approval_write",
                60,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def create_weekly_activity(
    payload: WeeklyActivityCreateRequest,
    faculty_account: FacultyAccount = Depends(get_current_faculty_ready),
    db: Session = Depends(get_db),
):
    return create_faculty_weekly_activity(db, faculty_account, payload)


@router.put(
    "/weekly-activities/{activity_id}",
    response_model=WeeklyActivityItem,
    dependencies=[
        Depends(
            rate_limit(
                "faculty_approval_write",
                60,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def edit_weekly_activity(
    activity_id: int,
    payload: WeeklyActivityUpdateRequest,
    faculty_account: FacultyAccount = Depends(get_current_faculty_ready),
    db: Session = Depends(get_db),
):
    return update_faculty_weekly_activity(db, faculty_account, activity_id, payload)


@router.post(
    "/weekly-activities/bulk",
    response_model=list[WeeklyActivityItem],
    status_code=201,
    dependencies=[
        Depends(
            rate_limit(
                "faculty_approval_write",
                60,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def create_weekly_activities_bulk(
    payload: WeeklyActivityCreateRequest,
    faculty_account: FacultyAccount = Depends(get_current_faculty_ready),
    db: Session = Depends(get_db),
):
    return create_faculty_weekly_activities_bulk(db, faculty_account, payload)


@router.delete(
    "/weekly-activities/{activity_id}",
    dependencies=[
        Depends(
            rate_limit(
                "faculty_approval_write",
                60,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def remove_weekly_activity(
    activity_id: int,
    faculty_account: FacultyAccount = Depends(get_current_faculty_ready),
    db: Session = Depends(get_db),
):
    return delete_faculty_weekly_activity(db, faculty_account, activity_id)


@router.post(
    "/weekly-activities/{activity_id}/review",
    response_model=WeeklyActivityItem,
    dependencies=[
        Depends(
            rate_limit(
                "faculty_approval_write",
                60,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def review_weekly_activity(
    activity_id: int,
    payload: WeeklyActivityReviewRequest,
    faculty_account: FacultyAccount = Depends(get_current_faculty_ready),
    db: Session = Depends(get_db),
):
    return review_faculty_weekly_activity(db, faculty_account, activity_id, payload)


@router.get(
    "/weekly-activities/attachments/{attachment_id}",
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
def download_faculty_activity_attachment(
    attachment_id: int,
    faculty_account: FacultyAccount = Depends(get_current_faculty_ready),
    db: Session = Depends(get_db),
):
    att = db.query(WeeklyActivityAttachment).filter(WeeklyActivityAttachment.id == attachment_id).first()
    if att is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found.")
    act = db.query(WeeklyActivity).filter(WeeklyActivity.id == att.activity_id).first()
    if act is None or faculty_account.faculty_id is None or act.faculty_id != faculty_account.faculty_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission denied.")
    return Response(
        content=att.file_data,
        media_type=att.content_type,
        headers={"Content-Disposition": f'inline; filename="{att.file_name}"', "X-Content-Type-Options": "nosniff"},
    )


@router.get(
    "/visits",
    response_model=FacultyVisitsResponse,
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
def list_my_faculty_visits(
    academic_year: str | None = Query(default=None),
    faculty_account: FacultyAccount = Depends(get_current_faculty_ready),
    db: Session = Depends(get_db),
):
    return get_faculty_visits_summary(db, faculty_account, academic_year=academic_year)


@router.post(
    "/visits",
    response_model=FacultyVisitItem,
    status_code=201,
    dependencies=[
        Depends(
            rate_limit(
                "faculty_approval_write",
                30,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
async def create_faculty_visit(
    team_id: int = Form(...),
    photo: UploadFile = File(...),
    device_latitude: float | None = Form(default=None),
    device_longitude: float | None = Form(default=None),
    gps_status: str | None = Form(default=None),
    remarks: str | None = Form(default=None),
    faculty_account: FacultyAccount = Depends(get_current_faculty_ready),
    db: Session = Depends(get_db),
):
    return await upload_faculty_visit_photo(
        db,
        faculty_account,
        team_id=team_id,
        photo=photo,
        device_latitude=device_latitude,
        device_longitude=device_longitude,
        gps_status=gps_status,
        remarks=remarks,
    )


@router.get(
    "/visits/{visit_id}/photo",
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
def get_faculty_visit_photo(
    visit_id: int,
    faculty_account: FacultyAccount = Depends(get_current_faculty_ready),
    db: Session = Depends(get_db),
):
    visit = db.query(FacultyVisit).filter(FacultyVisit.id == visit_id).first()
    if visit is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Visit record not found.")
    if faculty_account.faculty_id is None or visit.faculty_id != faculty_account.faculty_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view this visit photograph.",
        )
    return Response(
        content=visit.image_data,
        media_type=visit.content_type,
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=300"},
    )


@router.post(
    "/my-teams/{team_id}/reject",
    response_model=TeamApprovalDecisionResponse,
    dependencies=[
        Depends(
            rate_limit(
                "faculty_approval_write",
                30,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def reject_faculty_team(
    team_id: int,
    payload: TeamRejectRequest,
    faculty_account: FacultyAccount = Depends(get_current_faculty_ready),
    db: Session = Depends(get_db),
):
    return decide_faculty_team_approval(
        db,
        faculty_account,
        team_id,
        approve=False,
        rejection_reason=payload.rejection_reason,
    )


@router.put(
    "/teams/{team_id}/evaluation",
    response_model=TeamEvaluationItem,
    dependencies=[
        Depends(
            rate_limit(
                "faculty_evaluation_write",
                30,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def update_faculty_team_evaluation(
    team_id: int,
    payload: TeamEvaluationUpdateRequest,
    faculty_account: FacultyAccount = Depends(get_current_faculty_ready),
    db: Session = Depends(get_db),
):
    return upsert_faculty_team_evaluation(db, faculty_account, team_id, payload)


@router.post(
    "/my-teams/{team_id}/meeting",
    response_model=FacultyMeetingVerifyResponse,
    dependencies=[
        Depends(
            rate_limit(
                "faculty_approval_write",
                60,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def verify_faculty_team_meeting_endpoint(
    team_id: int,
    payload: FacultyMeetingVerifyRequest,
    faculty_account: FacultyAccount = Depends(get_current_faculty_ready),
    db: Session = Depends(get_db),
):
    return verify_faculty_team_meeting(db, faculty_account, team_id, payload)


@router.get(
    "/my-teams/{team_id}/reviews",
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
def get_faculty_team_reviews(
    team_id: int,
    faculty_account: FacultyAccount = Depends(get_current_faculty_ready),
    db: Session = Depends(get_db),
):
    return list_faculty_team_reviews(db, faculty_account, team_id)


@router.post(
    "/my-teams/{team_id}/reviews",
    response_model=ProjectReviewItem,
    status_code=status.HTTP_201_CREATED,
    dependencies=[
        Depends(
            rate_limit(
                "faculty_evaluation_write",
                60,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def submit_faculty_team_review(
    team_id: int,
    payload: ProjectReviewCreateRequest,
    faculty_account: FacultyAccount = Depends(get_current_faculty_ready),
    db: Session = Depends(get_db),
):
    return create_faculty_project_review(db, faculty_account, team_id, payload)
