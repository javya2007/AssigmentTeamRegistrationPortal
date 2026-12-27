from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.dependencies import get_current_faculty, get_current_faculty_ready
from app.models import FacultyAccount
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
    FacultyLoginRequest,
    FacultyPortalDashboardResponse,
    TeamApprovalDecisionResponse,
    TeamEvaluationItem,
    TeamEvaluationUpdateRequest,
    TeamRejectRequest,
)
from app.services.faculty_service import (
    decide_faculty_team_approval,
    get_faculty_assigned_team_detail,
    get_faculty_portal_dashboard,
    serialize_faculty_account,
    upsert_faculty_team_evaluation,
)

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
    faculty_account: FacultyAccount = Depends(get_current_faculty_ready),
    db: Session = Depends(get_db),
):
    teams = get_faculty_portal_dashboard(db, faculty_account).allocated_teams
    if approval_status and approval_status.strip().upper() in ("PENDING", "APPROVED", "REJECTED"):
        target = approval_status.strip().upper()
        teams = [t for t in teams if (t.approval_status or "PENDING") == target]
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
