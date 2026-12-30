from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.dependencies import get_current_faculty, get_token_payload
from app.models import Admin, FacultyAccount, Student, Team, TeamMember
from app.rate_limit import check_student_login_account_rate_limit, rate_limit
from app.schemas import (
    AdminLoginRequest,
    AuthUserResponse,
    FacultyChangePasswordRequest,
    FacultyLoginRequest,
    StudentLoginRequest,
)
from app.security import (
    ACCESS_COOKIE_NAME,
    create_access_token,
    hash_secret,
    verify_secret,
)
from app.services.server_management_service import ensure_student_portal_available
from app.services.validation import parse_flexible_dob

router = APIRouter(prefix="/api/auth", tags=["Authentication"])
settings = get_settings()


def _resolve_student_team_role(db: Session, student: Student) -> tuple[bool, bool]:
    """Return (has_submitted_team, is_team_leader) for the authenticated student."""
    membership = (
        db.query(TeamMember)
        .filter(
            (TeamMember.student_id == student.id)
            | (
                func.upper(func.trim(TeamMember.registration_number))
                == student.registration_number
            )
        )
        .first()
    )
    if membership is None:
        return False, False
    team = db.query(Team).filter(Team.id == membership.team_id).first()
    is_leader = bool(
        membership.is_leader
        or membership.member_order == 1
        or (team is not None and team.leader_student_id == student.id)
    )
    return True, is_leader


def _set_auth_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=ACCESS_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite=settings.resolved_cookie_samesite,
        secure=settings.resolved_cookie_secure,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        path="/",
    )


@router.post(
    "/student/login",
    dependencies=[
        Depends(
            rate_limit(
                "student_login_ip",
                settings.RATE_LIMIT_STUDENT_LOGIN_IP_PER_MIN,
                60,
                key_by="ip",
            )
        )
    ],
)
def student_login(
    payload: StudentLoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    check_student_login_account_rate_limit(
        request, response, payload.registration_number
    )
    ensure_student_portal_available(db)
    student = (
        db.query(Student)
        .filter(
            func.upper(func.trim(Student.registration_number))
            == payload.registration_number
        )
        .first()
    )
    if student is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid registration number or date of birth.",
        )

    dob_input = payload.password.strip()
    try:
        parsed_dob = parse_flexible_dob(dob_input)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Enter your Date of Birth in DD/MM/YYYY, DD-MM-YYYY, or YYYY-MM-DD format.",
        ) from exc

    if parsed_dob != student.date_of_birth:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid registration number or date of birth.",
        )

    has_team, is_team_leader = _resolve_student_team_role(db, student)
    token = create_access_token(
        subject=student.registration_number,
        role="student",
    )
    _set_auth_cookie(response, token)

    return {
        "access_token": token,
        "token_type": "bearer",
        "user": AuthUserResponse(
            role="student",
            user_id=student.id,
            identifier=student.registration_number,
            name=student.name,
            has_submitted_team=has_team,
            is_team_leader=is_team_leader,
        ),
    }


@router.post(
    "/admin/login",
    dependencies=[
        Depends(
            rate_limit(
                "admin_login",
                settings.RATE_LIMIT_ADMIN_LOGIN_PER_MIN,
                60,
                key_by="ip",
            )
        )
    ],
)
def admin_login(
    payload: AdminLoginRequest,
    response: Response,
    db: Session = Depends(get_db),
):
    admin = (
        db.query(Admin)
        .filter(
            (Admin.username == payload.username)
            | (Admin.email == payload.username)
        )
        .first()
    )
    if (
        admin is None
        or not admin.is_active
        or not verify_secret(payload.password, admin.password_hash)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid administrator credentials.",
        )

    token = create_access_token(
        subject=admin.username,
        role="admin",
    )
    _set_auth_cookie(response, token)

    return {
        "access_token": token,
        "token_type": "bearer",
        "user": AuthUserResponse(
            role="admin",
            user_id=admin.id,
            identifier=admin.username,
            name=admin.full_name,
            has_submitted_team=False,
        ),
    }


@router.post(
    "/faculty/login",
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
def faculty_login(
    payload: FacultyLoginRequest,
    response: Response,
    db: Session = Depends(get_db),
):
    faculty_account = (
        db.query(FacultyAccount)
        .filter(func.lower(FacultyAccount.username) == payload.username)
        .first()
    )
    if (
        faculty_account is None
        or not faculty_account.is_active
        or not verify_secret(payload.password, faculty_account.password_hash)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid faculty username or password.",
        )

    token = create_access_token(
        subject=faculty_account.username,
        role="faculty",
    )
    _set_auth_cookie(response, token)

    return {
        "access_token": token,
        "token_type": "bearer",
        "user": AuthUserResponse(
            role="faculty",
            user_id=faculty_account.id,
            identifier=faculty_account.username,
            name=faculty_account.faculty_name,
            has_submitted_team=False,
            must_change_password=faculty_account.must_change_password,
            faculty_id=faculty_account.faculty_id,
        ),
    }


@router.post(
    "/faculty/change-password",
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
def faculty_change_password(
    payload: FacultyChangePasswordRequest,
    faculty_account: FacultyAccount = Depends(get_current_faculty),
    db: Session = Depends(get_db),
):
    if not verify_secret(payload.current_password, faculty_account.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Current password is incorrect.",
        )

    faculty_account.password_hash = hash_secret(payload.new_password)
    faculty_account.must_change_password = False
    db.commit()
    db.refresh(faculty_account)

    return AuthUserResponse(
        role="faculty",
        user_id=faculty_account.id,
        identifier=faculty_account.username,
        name=faculty_account.faculty_name,
        has_submitted_team=False,
        must_change_password=faculty_account.must_change_password,
        faculty_id=faculty_account.faculty_id,
    )


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(
        key=ACCESS_COOKIE_NAME,
        path="/",
        httponly=True,
        samesite=settings.resolved_cookie_samesite,
        secure=settings.resolved_cookie_secure,
    )
    return {"message": "Logged out successfully."}


@router.get(
    "/me",
    response_model=AuthUserResponse,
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
def get_me(
    payload: dict = Depends(get_token_payload),
    db: Session = Depends(get_db),
):
    role = payload.get("role")
    sub = payload.get("sub")
    if role == "student":
        ensure_student_portal_available(db)
        student = (
            db.query(Student).filter(Student.registration_number == sub).first()
        )
        if student is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Student session invalid.",
            )
        has_team, is_team_leader = _resolve_student_team_role(db, student)
        return AuthUserResponse(
            role="student",
            user_id=student.id,
            identifier=student.registration_number,
            name=student.name,
            has_submitted_team=has_team,
            is_team_leader=is_team_leader,
        )

    if role == "admin":
        admin = (
            db.query(Admin)
            .filter(Admin.username == sub, Admin.is_active.is_(True))
            .first()
        )
        if admin is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Administrator session invalid.",
            )
        return AuthUserResponse(
            role="admin",
            user_id=admin.id,
            identifier=admin.username,
            name=admin.full_name,
            has_submitted_team=False,
        )

    if role == "faculty":
        faculty_account = (
            db.query(FacultyAccount)
            .filter(
                func.lower(FacultyAccount.username) == str(sub).strip().lower(),
                FacultyAccount.is_active.is_(True),
            )
            .first()
        )
        if faculty_account is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Faculty session invalid.",
            )
        return AuthUserResponse(
            role="faculty",
            user_id=faculty_account.id,
            identifier=faculty_account.username,
            name=faculty_account.faculty_name,
            has_submitted_team=False,
            must_change_password=faculty_account.must_change_password,
            faculty_id=faculty_account.faculty_id,
        )

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session."
    )
