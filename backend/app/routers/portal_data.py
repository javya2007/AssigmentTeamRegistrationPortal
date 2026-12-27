from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.config import get_settings
from app.database import get_db
from app.dependencies import get_token_payload
from app.models import Admin, FacultyAccount, FacultyTeamAllocation, Student, Team, TeamMember
from app.rate_limit import rate_limit
from app.schemas import AdminStudentListItem, TeamResponse
from app.services.team_service import serialize_team
from app.services.validation import (
    format_cgpa_display,
    normalize_reg_no,
    resolve_student_group_code,
    resolve_student_group_display,
)

settings = get_settings()
router = APIRouter(tags=["Students & Teams Directory"])


def _require_admin_or_faculty(
    payload: dict = Depends(get_token_payload),
    db: Session = Depends(get_db),
) -> dict:
    role = payload.get("role")
    sub = payload.get("sub")
    if role == "admin":
        admin = (
            db.query(Admin)
            .filter(Admin.username == sub, Admin.is_active.is_(True))
            .first()
        )
        if admin is not None:
            return payload
    elif role == "faculty":
        fac = (
            db.query(FacultyAccount)
            .filter(
                func.lower(FacultyAccount.username) == str(sub or "").strip().lower(),
                FacultyAccount.is_active.is_(True),
            )
            .first()
        )
        if fac is not None:
            return payload
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Administrator or Faculty access required.",
    )


def _serialize_student_item(student: Student) -> AdminStudentListItem:
    membership = student.team_membership
    is_registered = membership is not None
    team_num = membership.team.team_number if membership and membership.team else None
    group_code = resolve_student_group_code(student.group_name, student.section)
    group_display = resolve_student_group_display(student.group_name, student.section)
    resolved_mobile = (
        (membership.mobile_number or student.mobile_number) if is_registered else student.mobile_number
    )
    resolved_email = (
        (membership.email or student.email) if is_registered else student.email
    )
    return AdminStudentListItem(
        id=student.id,
        registration_number=student.registration_number,
        name=student.name,
        date_of_birth=student.date_of_birth,
        is_password_set=student.is_password_set,
        gender=student.gender,
        mobile_number=resolved_mobile,
        email=resolved_email,
        cgpa=float(student.cgpa) if student.cgpa is not None else None,
        cgpa_display=format_cgpa_display(student.cgpa),
        branch=student.branch or "CSE",
        year=student.year or "III Year",
        section=student.section,
        group_name=group_code,
        group_display=group_display,
        is_registered=is_registered,
        team_number=team_num,
        is_team_leader=membership.is_leader if membership else False,
        created_at=student.created_at,
    )


@router.get(
    "/api/students",
    response_model=list[AdminStudentListItem],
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
def get_all_students(
    section: str | None = Query(default=None),
    _actor: dict = Depends(_require_admin_or_faculty),
    db: Session = Depends(get_db),
):
    query = db.query(Student).options(
        joinedload(Student.team_membership).joinedload(TeamMember.team)
    )
    if section and section.strip():
        query = query.filter(Student.section == section.strip().upper())
    students = query.order_by(Student.registration_number.asc()).all()
    return [_serialize_student_item(s) for s in students]


@router.get(
    "/api/students/{registration_number}",
    response_model=AdminStudentListItem,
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
def get_student_by_registration_number(
    registration_number: str,
    _actor: dict = Depends(_require_admin_or_faculty),
    db: Session = Depends(get_db),
):
    reg = normalize_reg_no(registration_number)
    student = (
        db.query(Student)
        .options(joinedload(Student.team_membership).joinedload(TeamMember.team))
        .filter(Student.registration_number == reg)
        .first()
    )
    if student is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Student '{reg}' not found.",
        )
    return _serialize_student_item(student)


@router.get(
    "/api/teams",
    response_model=list[TeamResponse],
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
def get_all_teams(
    _actor: dict = Depends(_require_admin_or_faculty),
    db: Session = Depends(get_db),
):
    teams = (
        db.query(Team)
        .options(
            joinedload(Team.members).joinedload(TeamMember.student),
            joinedload(Team.terms_acceptance),
            joinedload(Team.email_logs),
            joinedload(Team.faculty_allocation).joinedload(FacultyTeamAllocation.faculty),
        )
        .order_by(Team.team_number.asc())
        .all()
    )
    return [serialize_team(t) for t in teams]


@router.get(
    "/api/teams/{team_number}",
    response_model=TeamResponse,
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
def get_team_by_number(
    team_number: str,
    _actor: dict = Depends(_require_admin_or_faculty),
    db: Session = Depends(get_db),
):
    t_num = team_number.strip().upper()
    team = (
        db.query(Team)
        .options(
            joinedload(Team.members).joinedload(TeamMember.student),
            joinedload(Team.terms_acceptance),
            joinedload(Team.email_logs),
            joinedload(Team.faculty_allocation).joinedload(FacultyTeamAllocation.faculty),
        )
        .filter(func.upper(Team.team_number) == t_num)
        .first()
    )
    if team is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Team '{t_num}' not found.",
        )
    return serialize_team(team)
