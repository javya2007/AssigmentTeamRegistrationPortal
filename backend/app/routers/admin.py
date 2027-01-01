import logging
from datetime import date
from math import ceil

from fastapi import APIRouter, Body, Depends, File, HTTPException, Query, Response, UploadFile, status
from fastapi.responses import JSONResponse
from sqlalchemy import case, func
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.cache import cache_delete, cache_get_json, cache_get_or_set_json, cache_set_json
from app.config import get_settings
from app.database import get_db
from app.dependencies import get_current_admin
from app.models import (
    Admin,
    EmailLog,
    Faculty,
    FacultyTeamAllocation,
    FacultyVisit,
    ProjectReview,
    ProjectTitleSubmission,
    Student,
    StudentImportLog,
    Team,
    TeamEvaluation,
    TeamMember,
    WeeklyActivity,
)
from app.rate_limit import rate_limit
from app.schemas import (
    AdminDashboardStats,
    AdminEmailOverviewResponse,
    AdminFacultyAnalyticsRow,
    AdminFacultyApprovalSummary,
    AdminFacultyMonitoringAnalyticsResponse,
    AdminMonitoringOverviewResponse,
    AdminProjectStatusBucket,
    AdminRecentVisitItem,
    AdminStudentCreateRequest,
    AdminStudentListItem,
    AdminTeamApprovalsResponse,
    AdminWeeklyActivityMonitoringResponse,
    BatchStudentImportResponse,
    BulkEmailPreviewResponse,
    BulkEmailRetryResponse,
    ClearAllTeamsResponse,
    EmailConfigStatusResponse,
    EmailConfigUpdateRequest,
    EmailLogItem,
    EmailReconciliationReportResponse,
    FinalAcceptanceRecoveryPreviewResponse,
    FinalAcceptanceRecoveryResponse,
    ResendTestRequest,
    ResendTestResponse,
    ResendVerifyResponse,
    ServerActionResponse,
    ServerStatusResponse,
    StudentDataManagementOverview,
    StudentImportLogItem,
    StudentUploadResponse,
    TeamClearResponse,
    TeamEmailRetryResponse,
    TeamImportResponse,
    TeamResponse,
)
from app.security import hash_secret
from app.services.batch_student_import_service import process_batch_student_import
from app.services.email_service import (
    compute_email_coverage_stats,
    get_email_config_status,
    get_email_queue_state,
    pause_email_queue,
    preview_bulk_student_emails,
    preview_missing_final_acceptance_emails,
    reconcile_email_statistics,
    recover_missing_final_acceptance_emails,
    resend_single_email_log,
    resume_email_queue,
    retry_all_failed_emails,
    save_email_config,
    send_all_registered_team_emails,
    send_resend_test_email,
    send_team_confirmation_emails,
    verify_resend_configuration,
)
from app.services.excel_service import (
    REPORT_BUILDERS,
    build_all_reports_zip,
    build_report_bytes,
)
from app.services.server_management_service import (
    get_portal_availability,
    get_server_status,
    trigger_faculty_server_start,
    trigger_faculty_server_stop,
    trigger_server_start,
    trigger_server_stop,
)
from app.services.validation import resolve_team_academic_year
from app.services.weekly_activity_service import get_admin_weekly_activity_monitoring
from app.services.student_import_service import (
    _compute_file_hash,
    generate_sample_template_xlsx,
    get_student_data_management_overview,
    import_latest_from_data_dir,
    import_students_from_file,
    record_student_import_log,
)
from app.services.team_import_service import process_complete_team_import
from app.services.team_service import (
    clear_all_team_registrations,
    clear_team_registration,
    find_contact_conflicts,
    serialize_team,
)
from app.services.validation import (
    DUPLICATE_EMAIL_MESSAGE,
    DUPLICATE_MOBILE_MESSAGE,
    format_cgpa_display,
    normalize_email,
    normalize_mobile,
    parse_dob_ddmmyyyy,
    resolve_student_group_code,
    resolve_student_group_display,
)

settings = get_settings()
ADMIN_STATS_CACHE_KEY = "admin:stats:v2"
MAX_IMPORT_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
ALLOWED_IMPORT_EXTENSIONS = (".xlsx", ".xlsm", ".csv")
router = APIRouter(prefix="/api/admin", tags=["Admin"])


async def _read_bounded_upload(
    file: UploadFile,
    *,
    max_bytes: int = MAX_IMPORT_UPLOAD_BYTES,
    allowed_exts: tuple[str, ...] = ALLOWED_IMPORT_EXTENSIONS,
) -> bytes:
    filename = (file.filename or "").strip()
    if not filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No file uploaded.",
        )
    if allowed_exts and not filename.lower().endswith(allowed_exts):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file format. Allowed: {', '.join(allowed_exts)}.",
        )
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"Uploaded file exceeds maximum allowed size ({max_bytes // (1024 * 1024)} MB).",
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _serialize_admin_student(student: Student) -> AdminStudentListItem:
    membership = student.team_membership
    is_registered = membership is not None
    team_num = membership.team.team_number if membership and membership.team else None
    group_code = resolve_student_group_code(student.group_name, student.section)
    group_display = resolve_student_group_display(student.group_name, student.section)
    resolved_mobile = (
        (membership.mobile_number or student.mobile_number) if is_registered else None
    )
    resolved_email = (
        (membership.email or student.email) if is_registered else None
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
    "/stats",
    response_model=AdminDashboardStats,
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
def get_dashboard_stats(
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    def _load_stats() -> dict:
        total_students = db.query(func.count(Student.id)).scalar() or 0
        batch_agg = db.query(
            func.coalesce(
                func.sum(
                    case(
                        ((Student.semester == "III-II") | (Student.year == "III Year"), 1),
                        else_=0,
                    )
                ),
                0,
            ),
            func.coalesce(
                func.sum(
                    case(
                        ((Student.semester == "II-II") | (Student.year == "II Year"), 1),
                        else_=0,
                    )
                ),
                0,
            ),
        ).one()
        iii_ii_students = int(batch_agg[0] or 0)
        ii_ii_students = int(batch_agg[1] or 0)
        team_agg = db.query(
            func.count(Team.id),
            func.coalesce(func.sum(case((Team.team_size == 2, 1), else_=0)), 0),
            func.coalesce(func.sum(case((Team.team_size == 3, 1), else_=0)), 0),
            func.coalesce(func.sum(case((Team.team_size == 4, 1), else_=0)), 0),
        ).one()

        total_teams = int(team_agg[0] or 0)
        two_member_teams = int(team_agg[1] or 0)
        three_member_teams = int(team_agg[2] or 0)
        four_member_teams = int(team_agg[3] or 0)

        total_registered_students = (
            db.query(func.count(func.distinct(TeamMember.student_id))).scalar() or 0
        )
        students_not_registered = max(0, total_students - total_registered_students)

        email_agg = db.query(
            func.coalesce(func.sum(case((EmailLog.status == "SENT", 1), else_=0)), 0),
            func.coalesce(func.sum(case((EmailLog.status == "FAILED", 1), else_=0)), 0),
            func.coalesce(func.sum(case((EmailLog.status == "PENDING", 1), else_=0)), 0),
        ).one()

        fac_agg = db.query(
            func.count(Faculty.id),
            func.coalesce(func.sum(case((Faculty.status == "Active", 1), else_=0)), 0),
        ).one()
        total_faculty = int(fac_agg[0] or 0)
        active_faculty = int(fac_agg[1] or 0)

        alloc_agg = (
            db.query(
                func.count(FacultyTeamAllocation.id),
                func.coalesce(func.sum(Team.team_size), 0),
                func.count(func.distinct(FacultyTeamAllocation.faculty_id)),
            )
            .join(Team, Team.id == FacultyTeamAllocation.team_id)
            .one()
        )
        total_allocated_teams = int(alloc_agg[0] or 0)
        unallocated_teams = max(0, total_teams - total_allocated_teams)
        total_students_under_faculty = int(alloc_agg[1] or 0)
        faculty_with_allocated_teams = int(alloc_agg[2] or 0)

        availability = get_portal_availability(db)
        return AdminDashboardStats(
            total_students=total_students,
            total_teams=total_teams,
            two_member_teams=two_member_teams,
            three_member_teams=three_member_teams,
            four_member_teams=four_member_teams,
            students_not_registered=students_not_registered,
            total_registered_students=total_registered_students,
            portal_status=availability.portal_status,
            team_selection_status=availability.team_selection_status,
            faculty_selection_status=availability.faculty_selection_status,
            email_sent_count=int(email_agg[0] or 0),
            email_failed_count=int(email_agg[1] or 0),
            email_pending_count=int(email_agg[2] or 0),
            total_faculty=total_faculty,
            active_faculty=active_faculty,
            faculty_with_allocated_teams=faculty_with_allocated_teams,
            total_allocated_teams=total_allocated_teams,
            unallocated_teams=unallocated_teams,
            total_students_under_faculty=total_students_under_faculty,
            iii_ii_students=iii_ii_students,
            ii_ii_students=ii_ii_students,
        ).model_dump()

    payload = cache_get_or_set_json(
        ADMIN_STATS_CACHE_KEY,
        settings.CACHE_ADMIN_STATS_TTL_SECONDS,
        _load_stats,
        validator=lambda d: isinstance(d, dict) and "total_students" in d,
    )
    return AdminDashboardStats(**payload)


@router.get(
    "/monitoring-overview",
    response_model=AdminMonitoringOverviewResponse,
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
def get_admin_monitoring_overview(
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    teams = db.query(Team).all()
    latest_titles_by_team: dict[int, ProjectTitleSubmission] = {}
    for sub in (
        db.query(ProjectTitleSubmission)
        .order_by(ProjectTitleSubmission.version.asc(), ProjectTitleSubmission.id.asc())
        .all()
    ):
        latest_titles_by_team[sub.team_id] = sub

    second_year_teams = 0
    third_year_teams = 0
    unclassified_teams = 0
    titles_not_submitted = 0
    titles_pending = 0
    titles_approved = 0
    titles_rejected = 0

    for t in teams:
        yr, _, _ = resolve_team_academic_year(t.team_number)
        if yr == "Second Year":
            second_year_teams += 1
        elif yr == "Third Year":
            third_year_teams += 1
        else:
            unclassified_teams += 1

        latest_sub = latest_titles_by_team.get(t.id)
        t_status = (latest_sub.status if latest_sub else "NOT_SUBMITTED").upper()
        if t_status == "APPROVED":
            titles_approved += 1
        elif t_status in ("PENDING_REVIEW", "PENDING", "RESUBMITTED"):
            titles_pending += 1
        elif t_status == "REJECTED":
            titles_rejected += 1
        else:
            titles_not_submitted += 1

    activities = (
        db.query(WeeklyActivity)
        .options(joinedload(WeeklyActivity.progress_entries))
        .all()
    )
    today = date.today()
    activities_completed = 0
    activities_in_progress = 0
    activities_not_started = 0
    activities_overdue = 0

    for act in activities:
        latest = act.progress_entries[-1] if act.progress_entries else None
        st = (latest.status if latest else "NOT_STARTED").upper()
        if st == "COMPLETED":
            activities_completed += 1
        elif st == "IN_PROGRESS":
            activities_in_progress += 1
        else:
            activities_not_started += 1
        if act.due_date and act.due_date < today and st != "COMPLETED":
            activities_overdue += 1

    visits = (
        db.query(FacultyVisit)
        .options(joinedload(FacultyVisit.team), joinedload(FacultyVisit.faculty))
        .order_by(FacultyVisit.uploaded_at.desc())
        .all()
    )
    visited_team_ids = {v.team_id for v in visits}
    total_teams_count = len(teams)
    teams_with_visits = len(visited_team_ids)
    teams_without_visits = max(0, total_teams_count - teams_with_visits)

    recent_visits = []
    for v in visits[:10]:
        team_num = v.team.team_number if v.team else "—"
        yr, _, _ = resolve_team_academic_year(team_num)
        recent_visits.append(
            AdminRecentVisitItem(
                id=v.id,
                team_id=v.team_id,
                team_number=team_num,
                academic_year=yr,
                faculty_name=v.faculty.name if v.faculty else "—",
                uploaded_at=v.uploaded_at,
                gps_status=v.gps_status,
                device_latitude=float(v.device_latitude) if v.device_latitude is not None else None,
                device_longitude=float(v.device_longitude) if v.device_longitude is not None else None,
                remarks=v.remarks,
            )
        )

    return AdminMonitoringOverviewResponse(
        second_year_teams=second_year_teams,
        third_year_teams=third_year_teams,
        unclassified_teams=unclassified_teams,
        titles_not_submitted=titles_not_submitted,
        titles_pending=titles_pending,
        titles_approved=titles_approved,
        titles_rejected=titles_rejected,
        total_weekly_activities=len(activities),
        activities_completed=activities_completed,
        activities_in_progress=activities_in_progress,
        activities_not_started=activities_not_started,
        activities_overdue=activities_overdue,
        total_visit_records=len(visits),
        teams_with_visits=teams_with_visits,
        teams_without_visits=teams_without_visits,
        recent_visits=recent_visits,
    )


def _derive_team_project_status(
    team: Team,
    has_faculty: bool,
    latest_title: ProjectTitleSubmission | None,
    latest_eval: TeamEvaluation | None,
    latest_review: ProjectReview | None,
) -> tuple[str, str]:
    """Return (status_key, label) for the 10-stage Project Status Analytics."""
    if not has_faculty:
        return ("FACULTY_NOT_SELECTED", "Faculty Not Selected")
    app_st = (getattr(team, "approval_status", "PENDING") or "PENDING").upper()
    if app_st == "PENDING":
        return ("FACULTY_APPROVAL_PENDING", "Faculty Approval Pending")
    if app_st == "REJECTED":
        return ("FACULTY_REJECTED", "Faculty Rejected")

    if latest_review is not None:
        if latest_review.progress_percentage >= 100 or latest_review.review_status == "COMPLETED" and latest_review.review_stage == "Final Review":
            return ("PROJECT_COMPLETED", "Project Completed")
        if latest_review.review_status in ("PENDING", "NEEDS_REVISION"):
            return ("PROJECT_REVIEW_PENDING", "Project Review Pending")
        return ("PROJECT_IN_PROGRESS", "Project In Progress")

    if latest_eval is not None and (latest_eval.assignment_status or "").upper() == "UNDER_REVIEW":
        return ("PROJECT_REVIEW_PENDING", "Project Review Pending")

    if latest_title is None:
        return ("PROJECT_TITLE_NOT_SUBMITTED", "Project Title Not Submitted")
    t_st = (latest_title.status or "").upper()
    if t_st in ("PENDING_REVIEW", "RESUBMITTED"):
        return ("PROJECT_TITLE_PENDING_REVIEW", "Project Title Pending Review")
    if t_st == "REJECTED":
        return ("PROJECT_TITLE_REJECTED", "Project Title Rejected")
    if t_st == "APPROVED":
        return ("PROJECT_TITLE_APPROVED", "Project Title Approved")
    return ("PROJECT_TITLE_NOT_SUBMITTED", "Project Title Not Submitted")


@router.get(
    "/faculty-monitoring-analytics",
    response_model=AdminFacultyMonitoringAnalyticsResponse,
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
def get_admin_faculty_monitoring_analytics(
    academic_year: str | None = Query(default=None),
    faculty_name: str | None = Query(default=None),
    department: str | None = Query(default=None),
    section: str | None = Query(default=None),
    approval_status: str | None = Query(default=None),
    meeting_status: str | None = Query(default=None),
    project_status: str | None = Query(default=None),
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    teams = (
        db.query(Team)
        .options(
            joinedload(Team.members),
            joinedload(Team.faculty_allocation).joinedload(FacultyTeamAllocation.faculty),
        )
        .all()
    )

    latest_titles: dict[int, ProjectTitleSubmission] = {}
    for sub in (
        db.query(ProjectTitleSubmission)
        .order_by(ProjectTitleSubmission.version.asc(), ProjectTitleSubmission.id.asc())
        .all()
    ):
        latest_titles[sub.team_id] = sub

    latest_evals: dict[int, TeamEvaluation] = {
        ev.team_id: ev for ev in db.query(TeamEvaluation).all()
    }

    latest_reviews: dict[int, ProjectReview] = {}
    for rev in (
        db.query(ProjectReview)
        .order_by(ProjectReview.review_number.asc(), ProjectReview.id.asc())
        .all()
    ):
        latest_reviews[rev.team_id] = rev

    all_faculties = db.query(Faculty).order_by(Faculty.name.asc()).all()
    faculty_names = sorted({f.name for f in all_faculties if f.name})
    departments = sorted({f.department for f in all_faculties if f.department})

    filtered_teams = []
    for t in teams:
        yr, _, _ = resolve_team_academic_year(t.team_number)
        if academic_year and academic_year.strip() and yr.lower() != academic_year.strip().lower():
            continue

        alloc = t.faculty_allocation
        fac = alloc.faculty if alloc else None
        if faculty_name and faculty_name.strip():
            if not fac or fac.name.lower() != faculty_name.strip().lower():
                continue
        if department and department.strip():
            if not fac or (fac.department or "").lower() != department.strip().lower():
                continue
        if section and section.strip():
            sec_target = section.strip().upper()
            if not any((m.section or "").upper() == sec_target for m in (t.members or [])):
                continue
        app_st = (getattr(t, "approval_status", "PENDING") or "PENDING").upper()
        if approval_status and approval_status.strip():
            if not fac or app_st != approval_status.strip().upper():
                continue

        confirmed = bool(getattr(t, "meeting_confirmed_by_student", False))
        f_meet_st = (getattr(t, "faculty_meeting_status", None) or "AWAITING_VERIFICATION").upper()
        if meeting_status and meeting_status.strip():
            ms_target = meeting_status.strip().upper()
            if ms_target == "CONFIRMED" and not confirmed:
                continue
            elif ms_target == "NOT_CONFIRMED" and confirmed:
                continue
            elif ms_target in ("AWAITING_VERIFICATION", "COMPLETED", "NOT_COMPLETED") and f_meet_st != ms_target:
                continue

        p_key, p_label = _derive_team_project_status(
            t,
            fac is not None,
            latest_titles.get(t.id),
            latest_evals.get(t.id),
            latest_reviews.get(t.id),
        )
        if project_status and project_status.strip():
            if p_key != project_status.strip().upper():
                continue

        filtered_teams.append((t, fac, p_key, p_label))

    # Meeting & Approval aggregations
    allocated_rows = [(t, fac) for (t, fac, _, _) in filtered_teams if fac is not None]
    total_allocated = len(allocated_rows)
    teams_confirmed = sum(1 for (t, _) in allocated_rows if getattr(t, "meeting_confirmed_by_student", False))
    teams_not_meeting = max(0, total_allocated - teams_confirmed)
    verified_completed = sum(
        1 for (t, _) in allocated_rows if (getattr(t, "faculty_meeting_status", "") or "").upper() == "COMPLETED"
    )
    verified_not_completed = sum(
        1 for (t, _) in allocated_rows if (getattr(t, "faculty_meeting_status", "") or "").upper() == "NOT_COMPLETED"
    )
    awaiting_verification = sum(
        1
        for (t, _) in allocated_rows
        if (getattr(t, "faculty_meeting_status", None) or "AWAITING_VERIFICATION").upper() == "AWAITING_VERIFICATION"
    )

    meeting_conf_pct = round((teams_confirmed / total_allocated) * 100, 1) if total_allocated else 0.0
    not_meeting_pct = round((teams_not_meeting / total_allocated) * 100, 1) if total_allocated else 0.0

    pending_approvals = sum(
        1 for (t, _) in allocated_rows if (getattr(t, "approval_status", "PENDING") or "PENDING").upper() == "PENDING"
    )
    approved_teams = sum(
        1 for (t, _) in allocated_rows if (getattr(t, "approval_status", "PENDING") or "PENDING").upper() == "APPROVED"
    )
    rejected_teams = sum(
        1 for (t, _) in allocated_rows if (getattr(t, "approval_status", "PENDING") or "PENDING").upper() == "REJECTED"
    )

    fac_map: dict[int, dict] = {}
    for t, fac in allocated_rows:
        is_avail = (
            bool(getattr(fac, "is_eligible_for_selection", True))
            and getattr(fac, "final_accepted_at", None) is None
            and fac.status == "Active"
        )
        bucket = fac_map.setdefault(
            fac.id,
            {
                "faculty_id": fac.id,
                "faculty_name": fac.name,
                "department": fac.department or "CSE",
                "total_assigned_teams": 0,
                "pending_teams": 0,
                "approved_teams": 0,
                "rejected_teams": 0,
                "is_available": is_avail,
                "availability_status": "AVAILABLE" if is_avail else "BLOCKED",
            },
        )
        bucket["total_assigned_teams"] += 1
        st = (getattr(t, "approval_status", "PENDING") or "PENDING").upper()
        if st == "APPROVED":
            bucket["approved_teams"] += 1
        elif st == "REJECTED":
            bucket["rejected_teams"] += 1
        else:
            bucket["pending_teams"] += 1

    faculty_rows = []
    for v in sorted(fac_map.values(), key=lambda x: x["faculty_name"]):
        tot = v["total_assigned_teams"]
        pct = round((v["approved_teams"] / tot) * 100, 1) if tot else 0.0
        faculty_rows.append(AdminFacultyAnalyticsRow(**v, approval_percentage=pct))

    # 10-status project distribution
    ordered_statuses = [
        ("FACULTY_NOT_SELECTED", "Faculty Not Selected"),
        ("FACULTY_APPROVAL_PENDING", "Faculty Approval Pending"),
        ("FACULTY_REJECTED", "Faculty Rejected"),
        ("PROJECT_TITLE_NOT_SUBMITTED", "Project Title Not Submitted"),
        ("PROJECT_TITLE_PENDING_REVIEW", "Project Title Pending Review"),
        ("PROJECT_TITLE_APPROVED", "Project Title Approved"),
        ("PROJECT_TITLE_REJECTED", "Project Title Rejected"),
        ("PROJECT_IN_PROGRESS", "Project In Progress"),
        ("PROJECT_REVIEW_PENDING", "Project Review Pending"),
        ("PROJECT_COMPLETED", "Project Completed"),
    ]
    status_counts = {k: 0 for k, _ in ordered_statuses}
    for _, _, p_key, _ in filtered_teams:
        status_counts[p_key] = status_counts.get(p_key, 0) + 1

    total_projects = len(filtered_teams)
    dist_buckets = [
        AdminProjectStatusBucket(
            status_key=k,
            label=lbl,
            count=status_counts.get(k, 0),
            percentage=round((status_counts.get(k, 0) / total_projects) * 100, 1)
            if total_projects
            else 0.0,
        )
        for k, lbl in ordered_statuses
    ]

    return AdminFacultyMonitoringAnalyticsResponse(
        total_allocated_teams=total_allocated,
        teams_confirmed_meeting=teams_confirmed,
        teams_not_meeting=teams_not_meeting,
        meetings_verified_completed=verified_completed,
        meetings_verified_not_completed=verified_not_completed,
        meetings_awaiting_verification=awaiting_verification,
        meeting_confirmation_percentage=meeting_conf_pct,
        not_meeting_percentage=not_meeting_pct,
        total_faculty_allocations=total_allocated,
        pending_approvals=pending_approvals,
        approved_teams=approved_teams,
        rejected_teams=rejected_teams,
        teams_waiting_new_faculty=rejected_teams,
        faculty_rows=faculty_rows,
        total_projects=total_projects,
        projects_in_progress=status_counts["PROJECT_IN_PROGRESS"],
        projects_pending_review=(
            status_counts["PROJECT_TITLE_PENDING_REVIEW"]
            + status_counts["PROJECT_REVIEW_PENDING"]
        ),
        projects_approved=status_counts["PROJECT_TITLE_APPROVED"],
        projects_rejected=status_counts["PROJECT_TITLE_REJECTED"],
        completed_projects=status_counts["PROJECT_COMPLETED"],
        project_status_distribution=dist_buckets,
        faculty_names=faculty_names,
        departments=departments,
    )


@router.get(
    "/weekly-activity-monitoring",
    response_model=AdminWeeklyActivityMonitoringResponse,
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
def admin_weekly_activity_monitoring(
    academic_year: str | None = Query(default=None),
    faculty_name: str | None = Query(default=None),
    team_number: str | None = Query(default=None),
    section: str | None = Query(default=None),
    week_number: int | None = Query(default=None),
    activity_status: str | None = Query(default=None),
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    return get_admin_weekly_activity_monitoring(
        db,
        academic_year=academic_year,
        faculty_name=faculty_name,
        team_number=team_number,
        section=section,
        week_number=week_number,
        activity_status=activity_status,
    )


@router.get(
    "/students",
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
def list_students(
    search: str | None = Query(default=None),
    section: str | None = Query(default=None),
    group_name: str | None = Query(default=None),
    registration_status: str | None = Query(default=None, alias="status"),
    page: int | None = Query(default=None, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    query = db.query(Student).options(
        joinedload(Student.team_membership).joinedload(TeamMember.team)
    )

    if search and search.strip():
        term = f"%{search.strip()}%"
        query = query.filter(
            (Student.registration_number.ilike(term))
            | (Student.name.ilike(term))
        )

    if section and section.strip():
        query = query.filter(Student.section == section.strip().upper())

    if registration_status == "registered":
        query = query.filter(Student.team_membership.has())
    elif registration_status == "unregistered":
        query = query.filter(~Student.team_membership.has())

    ordered = query.order_by(Student.registration_number.asc())
    if page is None:
        students = ordered.all()
        return [_serialize_admin_student(s) for s in students]

    total = query.order_by(None).count()
    total_pages = max(1, ceil(total / page_size))
    offset = (page - 1) * page_size
    students = ordered.offset(offset).limit(page_size).all()
    return {
        "items": [_serialize_admin_student(s) for s in students],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


@router.post(
    "/students",
    response_model=AdminStudentListItem,
    status_code=status.HTTP_201_CREATED,
)
def add_student(
    payload: AdminStudentCreateRequest,
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    existing = (
        db.query(Student)
        .filter(Student.registration_number == payload.registration_number)
        .first()
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Student {payload.registration_number} already exists.",
        )

    norm_email = normalize_email(str(payload.email)) if payload.email else None
    norm_mobile = normalize_mobile(payload.mobile_number) if payload.mobile_number else None
    email_conflict, mobile_conflict = find_contact_conflicts(
        db,
        email=norm_email,
        mobile_number=norm_mobile,
    )
    if email_conflict:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=DUPLICATE_EMAIL_MESSAGE,
        )
    if mobile_conflict:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=DUPLICATE_MOBILE_MESSAGE,
        )

    dob = parse_dob_ddmmyyyy(payload.date_of_birth)
    resolved_group = resolve_student_group_code(payload.group_name, payload.section)
    student = Student(
        registration_number=payload.registration_number,
        name=payload.name,
        date_of_birth=dob,
        password_hash=hash_secret(payload.date_of_birth),
        is_password_set=False,
        gender=payload.gender,
        mobile_number=norm_mobile or None,
        email=norm_email or None,
        cgpa=payload.cgpa,
        branch=payload.branch or "CSE",
        year=payload.year or "III Year",
        section=payload.section,
        group_name=resolved_group,
    )
    db.add(student)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        err_msg = str(exc.orig or exc).lower()
        if "email" in err_msg:
            detail = DUPLICATE_EMAIL_MESSAGE
        elif "mobile" in err_msg:
            detail = DUPLICATE_MOBILE_MESSAGE
        else:
            detail = f"Student {payload.registration_number} already exists."
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=detail,
        ) from exc
    db.refresh(student)
    cache_delete(ADMIN_STATS_CACHE_KEY)
    return _serialize_admin_student(student)


@router.post(
    "/students/upload",
    response_model=StudentUploadResponse,
    dependencies=[Depends(rate_limit("admin_student_upload", 10, 60))],
)
@router.post(
    "/students/import-excel",
    response_model=StudentUploadResponse,
    dependencies=[Depends(rate_limit("admin_student_upload", 10, 60))],
)
async def upload_students(
    file: UploadFile = File(...),
    dry_run: bool = Query(default=False),
    replace_missing: bool = Query(default=False),
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    if not file.filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No file uploaded.",
        )
    content = await _read_bounded_upload(file)
    file_hash = _compute_file_hash(content)
    try:
        res = import_students_from_file(
            db,
            file.filename,
            content,
            dry_run=dry_run,
            replace_missing=replace_missing,
        )
        if not dry_run:
            record_student_import_log(
                db,
                filename=file.filename,
                file_hash=file_hash,
                source_type="UPLOAD",
                admin_id=admin.id,
                admin_username=admin.username,
                summary=res,
            )
            cache_delete(ADMIN_STATS_CACHE_KEY)
        return res
    except ValueError as exc:
        if not dry_run:
            try:
                record_student_import_log(
                    db,
                    filename=file.filename,
                    file_hash=file_hash,
                    source_type="UPLOAD",
                    admin_id=admin.id,
                    admin_username=admin.username,
                    error_message=str(exc),
                )
            except Exception:
                pass
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@router.post(
    "/students/batch-import",
    response_model=BatchStudentImportResponse,
    dependencies=[Depends(rate_limit("admin_student_upload", 15, 60))],
)
async def batch_import_students(
    batch: str = Query(..., pattern="^(III-II CSE|II-II CSE)$"),
    dry_run: bool = Query(default=True),
    nominal_file: UploadFile = File(...),
    dob_file: UploadFile = File(...),
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    nominal_bytes = await _read_bounded_upload(nominal_file)
    dob_bytes = await _read_bounded_upload(dob_file)
    try:
        res = process_batch_student_import(
            db,
            batch=batch,
            nominal_filename=nominal_file.filename or "nominal.xlsx",
            nominal_content=nominal_bytes,
            dob_filename=dob_file.filename or "dob.xlsx",
            dob_content=dob_bytes,
            dry_run=dry_run,
            admin=admin,
        )
        if not dry_run:
            cache_delete(ADMIN_STATS_CACHE_KEY)
        return res
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.post(
    "/teams/import",
    response_model=TeamImportResponse,
    dependencies=[Depends(rate_limit("admin_student_upload", 15, 60))],
)
async def import_complete_teams(
    dry_run: bool = Query(default=True),
    file: UploadFile = File(...),
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    content = await _read_bounded_upload(file)
    try:
        return process_complete_team_import(
            db,
            filename=file.filename,
            content=content,
            dry_run=dry_run,
            admin=admin,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.get(
    "/import-history",
    response_model=list[StudentImportLogItem],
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
def get_import_history(
    limit: int = Query(default=25, ge=1, le=100),
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    logs = (
        db.query(StudentImportLog)
        .order_by(StudentImportLog.created_at.desc())
        .limit(limit)
        .all()
    )
    return [
        StudentImportLogItem(
            id=l.id,
            admin_username=l.admin_username,
            filename=l.filename,
            file_hash=l.file_hash,
            source_type=l.source_type,
            status=l.status,
            total_rows=l.total_rows,
            inserted_count=l.inserted_count,
            updated_count=l.updated_count,
            unchanged_count=l.unchanged_count,
            invalid_count=l.invalid_count,
            duplicate_count=l.duplicate_count,
            manual_verification_count=l.manual_verification_count,
            created_at=l.created_at,
        )
        for l in logs
    ]


@router.get(
    "/team-approvals",
    response_model=AdminTeamApprovalsResponse,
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
def get_admin_team_approvals(
    faculty_id: int | None = Query(default=None),
    academic_year: str | None = Query(default=None),
    approval_status: str | None = Query(default=None),
    team_number: str | None = Query(default=None),
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    query = (
        db.query(Team)
        .options(
            joinedload(Team.members).joinedload(TeamMember.student),
            joinedload(Team.terms_acceptance),
            joinedload(Team.email_logs),
            joinedload(Team.faculty_allocation).joinedload(FacultyTeamAllocation.faculty),
            joinedload(Team.leader),
        )
        .order_by(Team.team_number.asc())
    )
    all_teams = query.all()

    filtered: list[Team] = []
    fac_counts: dict[int, dict] = {}
    for t in all_teams:
        alloc = t.faculty_allocation
        fac = alloc.faculty if alloc else None
        st = getattr(t, "approval_status", "PENDING") or "PENDING"

        if fac is not None:
            entry = fac_counts.setdefault(
                fac.id,
                {
                    "faculty_id": fac.id,
                    "faculty_name": fac.name,
                    "faculty_code": fac.faculty_code,
                    "pending_count": 0,
                    "approved_count": 0,
                    "rejected_count": 0,
                    "total_assigned": 0,
                },
            )
            entry["total_assigned"] += 1
            if st == "APPROVED":
                entry["approved_count"] += 1
            elif st == "REJECTED":
                entry["rejected_count"] += 1
            else:
                entry["pending_count"] += 1

        if faculty_id is not None and (fac is None or fac.id != faculty_id):
            continue
        if approval_status and approval_status.strip().upper() in ("PENDING", "APPROVED", "REJECTED"):
            if st != approval_status.strip().upper():
                continue
        if team_number and team_number.strip():
            if team_number.strip().upper() not in (t.team_number or "").upper():
                continue
        if academic_year and academic_year.strip():
            ldr = t.leader
            t_year = "II Year" if ldr and ((ldr.year or "") == "II Year" or (ldr.semester or "") == "II-II") else "III Year"
            if t_year != academic_year.strip():
                continue
        filtered.append(t)

    serialized = [serialize_team(t) for t in filtered]
    return AdminTeamApprovalsResponse(
        total_teams=len(serialized),
        pending_count=sum(1 for t in serialized if t.approval_status == "PENDING"),
        approved_count=sum(1 for t in serialized if t.approval_status == "APPROVED"),
        rejected_count=sum(1 for t in serialized if t.approval_status == "REJECTED"),
        faculty_summary=[AdminFacultyApprovalSummary(**v) for v in fac_counts.values()],
        teams=serialized,
    )


@router.get(
    "/students/data-management",
    response_model=StudentDataManagementOverview,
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
def get_data_management_overview(
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    return get_student_data_management_overview(db)


@router.post(
    "/students/data-dir/preview",
    response_model=StudentUploadResponse,
    dependencies=[Depends(rate_limit("admin_student_upload", 15, 60))],
)
def preview_latest_data_dir_excel(
    replace_missing: bool = Query(default=False),
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    try:
        return import_latest_from_data_dir(
            db,
            dry_run=True,
            replace_missing=replace_missing,
            admin_id=admin.id,
            admin_username=admin.username,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.post(
    "/students/data-dir/import",
    response_model=StudentUploadResponse,
    dependencies=[Depends(rate_limit("admin_student_upload", 10, 60))],
)
def import_latest_data_dir_excel(
    replace_missing: bool = Query(default=False),
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    try:
        res = import_latest_from_data_dir(
            db,
            dry_run=False,
            replace_missing=replace_missing,
            admin_id=admin.id,
            admin_username=admin.username,
        )
        cache_delete(ADMIN_STATS_CACHE_KEY)
        return res
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.get("/students/template")
def download_student_upload_template(
    _admin: Admin = Depends(get_current_admin),
):
    xlsx_bytes = generate_sample_template_xlsx()
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="students_upload_template.xlsx"'
        },
    )


@router.get(
    "/teams",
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
def list_teams(
    group_name: str | None = Query(default=None),
    academic_year: str | None = Query(default=None),
    team_size: int | None = Query(default=None, ge=2, le=4),
    section: str | None = Query(default=None),
    search: str | None = Query(default=None),
    page: int | None = Query(default=None, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    query = db.query(Team).options(
        selectinload(Team.members).joinedload(TeamMember.student),
        joinedload(Team.terms_acceptance),
        selectinload(Team.email_logs),
        joinedload(Team.faculty_allocation).joinedload(FacultyTeamAllocation.faculty),
    )

    if team_size is not None:
        query = query.filter(Team.team_size == team_size)

    if academic_year and academic_year.strip():
        ay = academic_year.strip().lower()
        if ay in ("second year", "ii year", "ii-ii", "25cse"):
            query = query.filter(Team.team_number.ilike("25CSE%"))
        elif ay in ("third year", "iii year", "iii-ii", "24cse"):
            query = query.filter(Team.team_number.ilike("24CSE%"))
        elif ay == "unclassified":
            query = query.filter(
                ~(Team.team_number.ilike("24CSE%") | Team.team_number.ilike("25CSE%"))
            )

    if section and section.strip():
        sec = section.strip().upper()
        query = query.filter(Team.members.any(TeamMember.section == sec))

    if search and search.strip():
        term = f"%{search.strip()}%"
        query = query.filter(
            (Team.team_number.ilike(term))
            | (Team.members.any(TeamMember.registration_number.ilike(term)))
            | (Team.members.any(TeamMember.student_name.ilike(term)))
        )

    ordered = query.order_by(Team.team_number.asc())
    if page is None:
        teams = ordered.all()
        return [serialize_team(t) for t in teams]

    total = query.order_by(None).count()
    total_pages = max(1, ceil(total / page_size))
    offset = (page - 1) * page_size
    teams = ordered.offset(offset).limit(page_size).all()
    return {
        "items": [serialize_team(t) for t in teams],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


@router.post(
    "/teams/clear-all",
    response_model=ClearAllTeamsResponse,
    dependencies=[Depends(rate_limit("admin_clear_team", 10, 60))],
)
def clear_all_teams_endpoint(
    reason: str | None = Query(default=None),
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    return clear_all_team_registrations(db, admin, reason=reason)


@router.get("/teams/{team_id}", response_model=TeamResponse)
def get_team_details(
    team_id: int,
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    team = (
        db.query(Team)
        .options(
            joinedload(Team.members).joinedload(TeamMember.student),
            joinedload(Team.terms_acceptance),
            joinedload(Team.email_logs),
            joinedload(Team.faculty_allocation).joinedload(FacultyTeamAllocation.faculty),
        )
        .filter(Team.id == team_id)
        .first()
    )
    if team is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Team not found."
        )
    return serialize_team(team)


@router.post(
    "/teams/{team_id}/clear",
    response_model=TeamClearResponse,
    dependencies=[Depends(rate_limit("admin_clear_team", 15, 60))],
)
def clear_team_endpoint(
    team_id: int,
    reason: str | None = Query(default=None),
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    return clear_team_registration(db, team_id, admin, reason=reason)


@router.get("/emails/config", response_model=EmailConfigStatusResponse)
def get_admin_email_config(
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    try:
        return EmailConfigStatusResponse(**get_email_config_status(db))
    except SQLAlchemyError as exc:
        logging.getLogger(__name__).exception("Database error in GET /api/admin/emails/config")
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to load email configuration due to a database error.",
        ) from exc


@router.post(
    "/emails/config",
    response_model=EmailConfigStatusResponse,
    dependencies=[Depends(rate_limit("admin_email_config", 15, 60))],
)
def update_admin_email_config(
    payload: EmailConfigUpdateRequest,
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    try:
        return EmailConfigStatusResponse(**save_email_config(db, payload))
    except SQLAlchemyError as exc:
        logging.getLogger(__name__).exception("Database error in POST /api/admin/emails/config")
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to save email configuration due to a database error.",
        ) from exc


@router.get("/emails/template-preview")
def preview_email_template(
    template_key: str = Query(default="FACULTY_REQUEST_RECEIVED"),
    _admin: Admin = Depends(get_current_admin),
):
    from app.services.email_templates import render_template_preview

    return render_template_preview(template_key.strip().upper())


@router.get("/emails", response_model=AdminEmailOverviewResponse)
def list_email_logs(
    delivery_status: str | None = Query(default=None, alias="status"),
    notification_type: str | None = Query(default=None),
    recipient_role: str | None = Query(default=None),
    academic_year: str | None = Query(default=None),
    team_size: int | None = Query(default=None),
    approval_decision: str | None = Query(default=None),
    team_id: int | None = Query(default=None),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    try:
        query = db.query(EmailLog).options(
            joinedload(EmailLog.team), joinedload(EmailLog.member)
        )
        if delivery_status and delivery_status.strip():
            query = query.filter(EmailLog.status == delivery_status.strip().upper())
        if notification_type and notification_type.strip():
            query = query.filter(
                EmailLog.notification_type == notification_type.strip().upper()
            )
        if recipient_role and recipient_role.strip():
            query = query.filter(
                EmailLog.recipient_role == recipient_role.strip().upper()
            )
        if academic_year and academic_year.strip():
            query = query.filter(EmailLog.academic_year.ilike(f"%{academic_year.strip()}%"))
        if team_size is not None:
            query = query.filter(EmailLog.team_size == team_size)
        if approval_decision and approval_decision.strip():
            query = query.filter(
                EmailLog.approval_decision == approval_decision.strip().upper()
            )
        if team_id is not None:
            query = query.filter(EmailLog.team_id == team_id)
        if search and search.strip():
            term = f"%{search.strip()}%"
            query = query.outerjoin(TeamMember, EmailLog.team_member_id == TeamMember.id).filter(
                (EmailLog.recipient_email.ilike(term))
                | (EmailLog.recipient_name.ilike(term))
                | (EmailLog.subject.ilike(term))
                | (EmailLog.status.ilike(term))
                | (TeamMember.registration_number.ilike(term))
            )

        total = query.count()
        total_pages = max(1, ceil(total / page_size))
        offset = (page - 1) * page_size
        logs = (
            query.order_by(EmailLog.updated_at.desc(), EmailLog.id.desc())
            .offset(offset)
            .limit(page_size)
            .all()
        )

        cfg = get_email_config_status(db)
        cov_stats = compute_email_coverage_stats(
            db,
            notification_type=notification_type,
            academic_year=academic_year,
        )
        queue_state = get_email_queue_state()
    except SQLAlchemyError as exc:
        logging.getLogger(__name__).exception(
            "Database error in GET /api/admin/emails (page=%s, page_size=%s)",
            page,
            page_size,
        )
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to load email delivery logs due to a database schema or query error.",
        ) from exc

    return AdminEmailOverviewResponse(
        total_emails=cov_stats["total_emails"],
        eligible_students_count=cov_stats["eligible_students_count"],
        sent_count=cov_stats["student_notified_count"],
        accepted_count=cov_stats["gmail_accepted_count"],
        delivered_count=0,
        bounced_count=cov_stats["bounced_count"],
        complained_count=cov_stats["complained_count"],
        retry_count=cov_stats["retry_count"],
        failed_count=cov_stats["failed_count"],
        pending_count=cov_stats["pending_count"],
        sending_count=cov_stats["processing_count"],
        total_registered_students=cov_stats["total_registered_students"],
        valid_email_addresses=cov_stats["valid_email_addresses"],
        missing_email_addresses=cov_stats["missing_email_addresses"],
        invalid_email_addresses=0,
        duplicate_addresses=cov_stats["duplicate_addresses"],
        remaining_count=cov_stats["remaining_count"],
        total_teams=cov_stats["total_teams"],
        teams_notified_count=cov_stats["teams_notified_count"],
        fully_notified_teams=cov_stats["fully_notified_teams"],
        partially_notified_teams=cov_stats["partially_notified_teams"],
        not_notified_teams=cov_stats["not_notified_teams"],
        coverage_event=cov_stats["coverage_event"],
        coverage_academic_year=cov_stats["coverage_academic_year"],
        student_notified_count=cov_stats["student_notified_count"],
        student_coverage_pct=cov_stats["student_coverage_pct"],
        eligible_faculty_count=cov_stats["eligible_faculty_count"],
        faculty_notified_count=cov_stats["faculty_notified_count"],
        faculty_remaining_count=cov_stats["faculty_remaining_count"],
        faculty_coverage_pct=cov_stats["faculty_coverage_pct"],
        queued_count=cov_stats["queued_count"],
        processing_count=cov_stats["processing_count"],
        retry_scheduled_count=cov_stats["retry_scheduled_count"],
        cancelled_count=cov_stats["cancelled_count"],
        unknown_outcome_count=cov_stats["unknown_outcome_count"],
        gmail_accepted_count=cov_stats["gmail_accepted_count"],
        paused_due_to_quota=queue_state["paused_due_to_quota"],
        quota_pause_reason=queue_state["quota_pause_reason"],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
        resend_status=cfg["resend_status"],
        has_resend_api_key=cfg["has_resend_api_key"],
        has_webhook_secret=cfg["has_webhook_secret"],
        sender_email=cfg["sender_email"],
        sender_domain=cfg.get("sender_domain"),
        reply_to_email=cfg["reply_to_email"],
        domain_verification_warning=cfg.get("domain_verification_warning"),
        primary_provider=cfg.get("primary_provider", "GMAIL_API"),
        last_successful_at=cov_stats["last_successful_at"],
        logs=[
            EmailLogItem(
                id=l.id,
                team_id=l.team_id,
                team_number=l.team.team_number if l.team else None,
                team_member_id=l.team_member_id,
                faculty_id=getattr(l, "faculty_id", None),
                recipient_role=getattr(l, "recipient_role", "STUDENT") or "STUDENT",
                academic_year=getattr(l, "academic_year", None),
                team_size=getattr(l, "team_size", None),
                notification_type=getattr(l, "notification_type", "TEAM_REGISTRATION") or "TEAM_REGISTRATION",
                approval_decision=getattr(l, "approval_decision", None),
                recipient_name=l.recipient_name,
                recipient_email=l.recipient_email,
                subject=l.subject,
                primary_provider=getattr(l, "primary_provider", "GMAIL_API") or "GMAIL_API",
                fallback_provider=getattr(l, "fallback_provider", None),
                provider_used=getattr(l, "provider_used", None),
                provider_message_id=getattr(l, "provider_message_id", None),
                status=l.status,
                attempts=l.attempts,
                error_message=l.error_message,
                sent_at=l.sent_at,
                delivered_at=getattr(l, "delivered_at", None),
                last_webhook_event_type=getattr(l, "last_webhook_event_type", None),
                last_webhook_at=getattr(l, "last_webhook_at", None),
                created_at=l.created_at,
                updated_at=l.updated_at,
            )
            for l in logs
        ],
    )


@router.get("/emails/webhooks", response_model=list[EmailLogItem])
def list_recent_webhook_events(
    limit: int = Query(default=50, ge=1, le=200),
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    try:
        logs = (
            db.query(EmailLog)
            .options(joinedload(EmailLog.team))
            .filter(EmailLog.last_webhook_event_type.isnot(None))
            .order_by(EmailLog.last_webhook_at.desc(), EmailLog.updated_at.desc())
            .limit(limit)
            .all()
        )
    except SQLAlchemyError as exc:
        logging.getLogger(__name__).exception("Database error in GET /api/admin/emails/webhooks")
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to load Resend webhook events due to a database error.",
        ) from exc
    return [
        EmailLogItem(
            id=l.id,
            team_id=l.team_id,
            team_number=l.team.team_number if l.team else None,
            team_member_id=l.team_member_id,
            recipient_name=l.recipient_name,
            recipient_email=l.recipient_email,
            subject=l.subject,
            primary_provider=getattr(l, "primary_provider", "RESEND") or "RESEND",
            fallback_provider=getattr(l, "fallback_provider", None),
            provider_used=getattr(l, "provider_used", None),
            provider_message_id=getattr(l, "provider_message_id", None),
            status=l.status,
            attempts=l.attempts,
            error_message=l.error_message,
            sent_at=l.sent_at,
            delivered_at=getattr(l, "delivered_at", None),
            last_webhook_event_type=getattr(l, "last_webhook_event_type", None),
            last_webhook_at=getattr(l, "last_webhook_at", None),
            created_at=l.created_at,
            updated_at=l.updated_at,
        )
        for l in logs
    ]


@router.get("/emails/{log_id}", response_model=EmailLogItem)
def get_email_log_detail(
    log_id: int,
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    l = (
        db.query(EmailLog)
        .options(joinedload(EmailLog.team))
        .filter(EmailLog.id == log_id)
        .first()
    )
    if l is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Email log not found."
        )
    return EmailLogItem(
        id=l.id,
        team_id=l.team_id,
        team_number=l.team.team_number if l.team else None,
        team_member_id=l.team_member_id,
        recipient_name=l.recipient_name,
        recipient_email=l.recipient_email,
        subject=l.subject,
        primary_provider=getattr(l, "primary_provider", "RESEND") or "RESEND",
        fallback_provider=getattr(l, "fallback_provider", None),
        provider_used=getattr(l, "provider_used", None),
        provider_message_id=getattr(l, "provider_message_id", None),
        status=l.status,
        attempts=l.attempts,
        error_message=l.error_message,
        sent_at=l.sent_at,
        delivered_at=getattr(l, "delivered_at", None),
        last_webhook_event_type=getattr(l, "last_webhook_event_type", None),
        last_webhook_at=getattr(l, "last_webhook_at", None),
        created_at=l.created_at,
        updated_at=l.updated_at,
    )


@router.post(
    "/emails/{log_id}/resend",
    response_model=EmailLogItem,
    dependencies=[Depends(rate_limit("admin_email_send", 20, 60))],
)
def resend_single_email(
    log_id: int,
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    try:
        l = resend_single_email_log(db, log_id)
        cache_delete(ADMIN_STATS_CACHE_KEY)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from exc
    except SQLAlchemyError as exc:
        logging.getLogger(__name__).exception(
            "Database error in POST /api/admin/emails/%s/resend", log_id
        )
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to update email delivery log due to a database constraint or transaction error.",
        ) from exc
    return EmailLogItem(
        id=l.id,
        team_id=l.team_id,
        team_number=l.team.team_number if l.team else None,
        team_member_id=l.team_member_id,
        recipient_name=l.recipient_name,
        recipient_email=l.recipient_email,
        subject=l.subject,
        primary_provider=getattr(l, "primary_provider", "RESEND") or "RESEND",
        fallback_provider=getattr(l, "fallback_provider", None),
        provider_used=getattr(l, "provider_used", None),
        provider_message_id=getattr(l, "provider_message_id", None),
        status=l.status,
        attempts=l.attempts,
        error_message=l.error_message,
        sent_at=l.sent_at,
        delivered_at=getattr(l, "delivered_at", None),
        last_webhook_event_type=getattr(l, "last_webhook_event_type", None),
        last_webhook_at=getattr(l, "last_webhook_at", None),
        created_at=l.created_at,
        updated_at=l.updated_at,
    )


@router.post(
    "/teams/{team_id}/emails/send",
    response_model=TeamEmailRetryResponse,
    dependencies=[Depends(rate_limit("admin_email_send", 10, 60))],
)
@router.post(
    "/teams/{team_id}/emails/retry",
    response_model=TeamEmailRetryResponse,
    dependencies=[Depends(rate_limit("admin_email_send", 10, 60))],
)
def retry_team_emails(
    team_id: int,
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    try:
        result = send_team_confirmation_emails(db, team_id)
        cache_delete(ADMIN_STATS_CACHE_KEY)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    return TeamEmailRetryResponse(**result)


@router.get(
    "/emails/preview-bulk",
    response_model=BulkEmailPreviewResponse,
)
def preview_bulk_emails(
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    return BulkEmailPreviewResponse(**preview_bulk_student_emails(db))


@router.post(
    "/emails/send-all",
    response_model=BulkEmailRetryResponse,
    dependencies=[Depends(rate_limit("admin_email_send", 5, 60))],
)
def send_all_team_emails_bulk(
    limit_teams: int | None = Query(default=None, ge=1, le=500),
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    try:
        result = send_all_registered_team_emails(db, limit_teams=limit_teams)
        cache_delete(ADMIN_STATS_CACHE_KEY)
        return BulkEmailRetryResponse(**result)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except SQLAlchemyError as exc:
        logging.getLogger(__name__).exception(
            "Database error in POST /api/admin/emails/send-all (limit_teams=%s)",
            limit_teams,
        )
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Bulk email delivery failed due to a database error.",
        ) from exc
    except Exception as exc:
        logging.getLogger(__name__).exception(
            "Unexpected error in POST /api/admin/emails/send-all (limit_teams=%s)",
            limit_teams,
        )
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Bulk email delivery failed: {str(exc)[:200]}",
        ) from exc


@router.post(
    "/emails/retry-failed",
    response_model=BulkEmailRetryResponse,
    dependencies=[Depends(rate_limit("admin_email_send", 10, 60))],
)
def retry_failed_emails_bulk(
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    result = retry_all_failed_emails(db)
    cache_delete(ADMIN_STATS_CACHE_KEY)
    return BulkEmailRetryResponse(**result)


@router.get(
    "/emails/recover-final-acceptance/preview",
    response_model=FinalAcceptanceRecoveryPreviewResponse,
)
def preview_recover_final_acceptance_emails(
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    return FinalAcceptanceRecoveryPreviewResponse(
        **preview_missing_final_acceptance_emails(db)
    )


@router.post(
    "/emails/recover-final-acceptance",
    response_model=FinalAcceptanceRecoveryResponse,
    dependencies=[Depends(rate_limit("admin_email_send", 5, 60))],
)
def execute_recover_final_acceptance_emails(
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    result = recover_missing_final_acceptance_emails(db)
    cache_delete(ADMIN_STATS_CACHE_KEY)
    return FinalAcceptanceRecoveryResponse(**result)


@router.post(
    "/emails/reconcile",
    response_model=EmailReconciliationReportResponse,
    dependencies=[Depends(rate_limit("admin_email_config", 15, 60))],
)
def reconcile_admin_email_statistics(
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    result = reconcile_email_statistics(db)
    cache_delete(ADMIN_STATS_CACHE_KEY)
    return EmailReconciliationReportResponse(**result)


@router.post(
    "/emails/pause",
    dependencies=[Depends(rate_limit("admin_email_config", 15, 60))],
)
def admin_pause_email_queue(
    _admin: Admin = Depends(get_current_admin),
):
    return pause_email_queue()


@router.post(
    "/emails/resume",
    dependencies=[Depends(rate_limit("admin_email_config", 15, 60))],
)
def admin_resume_email_queue(
    _admin: Admin = Depends(get_current_admin),
):
    return resume_email_queue()


@router.post(
    "/emails/verify",
    response_model=ResendVerifyResponse,
    dependencies=[Depends(rate_limit("admin_email_config", 15, 60))],
)
def admin_verify_resend(
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    return ResendVerifyResponse(**verify_resend_configuration(db))


def _classify_email_provider_error(msg: str) -> tuple[int, str]:
    """Map upstream Gmail/email provider errors to non-portal HTTP status & structured error_code."""
    lower = (msg or "").lower()
    if (
        "incomplete" in lower
        or "not configured" in lower
        or "enter a valid" in lower
        or "invalid recipient" in lower
    ):
        return status.HTTP_400_BAD_REQUEST, "EMAIL_PROVIDER_UNCONFIGURED"
    if "invalid_grant" in lower or "expired or revoked" in lower:
        return status.HTTP_502_BAD_GATEWAY, "GMAIL_REFRESH_TOKEN_EXPIRED"
    if "unauthorized_client" in lower or "token refresh failed" in lower or "http 401" in lower:
        return status.HTTP_502_BAD_GATEWAY, "GMAIL_AUTH_FAILED"
    if "quota" in lower or "http 429" in lower:
        return status.HTTP_429_TOO_MANY_REQUESTS, "GMAIL_QUOTA_EXCEEDED"
    if "http 403" in lower or "permission" in lower:
        return status.HTTP_502_BAD_GATEWAY, "GMAIL_PERMISSION_DENIED"
    if "timed out" in lower or "timeout" in lower:
        return status.HTTP_504_GATEWAY_TIMEOUT, "EMAIL_PROVIDER_TIMEOUT"
    return status.HTTP_502_BAD_GATEWAY, "EMAIL_SEND_FAILED"


@router.post(
    "/emails/test",
    response_model=ResendTestResponse,
    dependencies=[Depends(rate_limit("admin_email_test", 10, 60))],
)
def admin_test_resend_email(
    payload: ResendTestRequest | None = Body(default=None),
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    recipient = (
        str(payload.recipient_email) if payload and payload.recipient_email else None
    )
    result = send_resend_test_email(db, recipient_email=recipient)
    if not result.get("ok"):
        msg = result.get("message") or "Test email delivery failed."
        code, error_code = _classify_email_provider_error(msg)
        return JSONResponse(
            status_code=code,
            content={"detail": msg, "error_code": error_code},
        )
    return ResendTestResponse(**result)


# ---------------------------------------------------------------------------
# Read-only Faculty-wise Approval Report (Admin-only, non-disruptive)
# Declared before /reports/{report_name} so FastAPI matches static routes first.
# ---------------------------------------------------------------------------


@router.get(
    "/reports/faculty-approvals",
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
def admin_get_faculty_approval_report(
    academic_year: str | None = Query(default=None),
    faculty_id: int | None = Query(default=None),
    team_size: int | None = Query(default=None),
    approval_status: str | None = Query(default=None),
    final_acceptance_status: str | None = Query(default=None),
    search: str | None = Query(default=None),
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    from app.services.faculty_approval_report_service import (
        get_faculty_approval_report_summary,
    )

    return get_faculty_approval_report_summary(
        db,
        academic_year=academic_year,
        faculty_id=faculty_id,
        team_size=team_size,
        approval_status=approval_status,
        final_acceptance_status=final_acceptance_status,
        search=search,
    )


@router.get(
    "/reports/faculty-approvals/export",
    dependencies=[
        Depends(
            rate_limit(
                "admin_reports",
                settings.RATE_LIMIT_ADMIN_REPORTS_PER_MIN,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def admin_export_faculty_approval_report(
    academic_year: str | None = Query(default=None),
    faculty_id: int | None = Query(default=None),
    team_size: int | None = Query(default=None),
    approval_status: str | None = Query(default=None),
    final_acceptance_status: str | None = Query(default=None),
    search: str | None = Query(default=None),
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    from app.services.faculty_approval_report_service import (
        build_faculty_approval_report_excel,
    )

    payload = build_faculty_approval_report_excel(
        db,
        academic_year=academic_year,
        faculty_id=faculty_id,
        team_size=team_size,
        approval_status=approval_status,
        final_acceptance_status=final_acceptance_status,
        search=search,
    )
    return Response(
        content=payload,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="Faculty_Approval_Report.xlsx"',
            "Cache-Control": "no-store",
        },
    )


@router.get(
    "/reports/faculty-approvals/teams",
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
def admin_get_faculty_approval_coverage_teams(
    bucket: str = Query(default="all"),
    academic_year: str | None = Query(default=None),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    from app.services.faculty_approval_report_service import (
        get_faculty_approval_coverage_teams,
    )

    return get_faculty_approval_coverage_teams(
        db,
        bucket=bucket,
        academic_year=academic_year,
        search=search,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/reports/faculty-approvals/{faculty_id}",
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
def admin_get_faculty_approval_report_detail(
    faculty_id: int,
    academic_year: str | None = Query(default=None),
    team_size: int | None = Query(default=None),
    approval_status: str | None = Query(default=None),
    final_acceptance_status: str | None = Query(default=None),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    from app.services.faculty_approval_report_service import (
        get_faculty_approval_report_detail,
    )

    return get_faculty_approval_report_detail(
        db,
        faculty_id,
        academic_year=academic_year,
        team_size=team_size,
        approval_status=approval_status,
        final_acceptance_status=final_acceptance_status,
        search=search,
        page=page,
        page_size=page_size,
    )


# ---------------------------------------------------------------------------
# Read-only Faculty-Wise Team Allocation Report (merged cells, Excel & PDF)
# ---------------------------------------------------------------------------


@router.get(
    "/reports/faculty-team-allocations",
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
def admin_get_faculty_team_allocation_report(
    academic_year: str | None = Query(default=None),
    faculty_id: int | None = Query(default=None),
    search: str | None = Query(default=None),
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    from app.services.faculty_team_allocation_report_service import (
        get_faculty_team_allocation_report,
    )

    return get_faculty_team_allocation_report(
        db,
        academic_year=academic_year,
        faculty_id=faculty_id,
        search=search,
    )


@router.get(
    "/reports/faculty-team-allocations/export",
    dependencies=[
        Depends(
            rate_limit(
                "admin_reports",
                settings.RATE_LIMIT_ADMIN_REPORTS_PER_MIN,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def admin_export_faculty_team_allocation_report(
    format: str = Query(default="xlsx"),
    academic_year: str | None = Query(default=None),
    faculty_id: int | None = Query(default=None),
    search: str | None = Query(default=None),
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    from app.services.faculty_team_allocation_report_service import (
        build_faculty_team_allocation_excel,
        build_faculty_team_allocation_pdf,
    )

    fmt = (format or "xlsx").strip().lower()
    if fmt == "pdf":
        payload = build_faculty_team_allocation_pdf(
            db,
            academic_year=academic_year,
            faculty_id=faculty_id,
            search=search,
        )
        return Response(
            content=payload,
            media_type="application/pdf",
            headers={
                "Content-Disposition": 'attachment; filename="Faculty_Wise_Team_Allocation_Report.pdf"',
                "Cache-Control": "no-store",
            },
        )
    payload = build_faculty_team_allocation_excel(
        db,
        academic_year=academic_year,
        faculty_id=faculty_id,
        search=search,
    )
    return Response(
        content=payload,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="Faculty_Wise_Team_Allocation_Report.xlsx"',
            "Cache-Control": "no-store",
        },
    )


@router.get(
    "/reports/all/zip",
    dependencies=[
        Depends(
            rate_limit(
                "admin_reports",
                settings.RATE_LIMIT_ADMIN_REPORTS_PER_MIN,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def download_all_reports_zip(
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    zip_bytes = build_all_reports_zip(db)
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": 'attachment; filename="College_Team_Reports.zip"'
        },
    )


@router.get(
    "/reports/{report_name}",
    dependencies=[
        Depends(
            rate_limit(
                "admin_reports",
                settings.RATE_LIMIT_ADMIN_REPORTS_PER_MIN,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def download_single_excel_report(
    report_name: str,
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    if report_name not in REPORT_BUILDERS:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unknown report '{report_name}'.",
        )
    xlsx_bytes = build_report_bytes(db, report_name)
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{report_name}"'
        },
    )


@router.get("/server/status", response_model=ServerStatusResponse)
def admin_server_status(
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    return get_server_status(db)


@router.post(
    "/server/start",
    response_model=ServerActionResponse,
    dependencies=[
        Depends(
            rate_limit(
                "admin_server_control",
                settings.RATE_LIMIT_ADMIN_SERVER_PER_MIN,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def admin_server_start(
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    return trigger_server_start(db, admin)


@router.post(
    "/server/stop",
    response_model=ServerActionResponse,
    dependencies=[
        Depends(
            rate_limit(
                "admin_server_control",
                settings.RATE_LIMIT_ADMIN_SERVER_PER_MIN,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def admin_server_stop(
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    return trigger_server_stop(db, admin)


@router.post(
    "/server/team-selection/start",
    response_model=ServerActionResponse,
    dependencies=[
        Depends(
            rate_limit(
                "admin_server_control",
                settings.RATE_LIMIT_ADMIN_SERVER_PER_MIN,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def admin_team_selection_server_start(
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    return trigger_server_start(db, admin)


@router.post(
    "/server/team-selection/stop",
    response_model=ServerActionResponse,
    dependencies=[
        Depends(
            rate_limit(
                "admin_server_control",
                settings.RATE_LIMIT_ADMIN_SERVER_PER_MIN,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def admin_team_selection_server_stop(
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    return trigger_server_stop(db, admin)


@router.post(
    "/server/faculty-selection/start",
    response_model=ServerActionResponse,
    dependencies=[
        Depends(
            rate_limit(
                "admin_server_control",
                settings.RATE_LIMIT_ADMIN_SERVER_PER_MIN,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def admin_faculty_selection_server_start(
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    return trigger_faculty_server_start(db, admin)


@router.post(
    "/server/faculty-selection/stop",
    response_model=ServerActionResponse,
    dependencies=[
        Depends(
            rate_limit(
                "admin_server_control",
                settings.RATE_LIMIT_ADMIN_SERVER_PER_MIN,
                60,
                key_by="user_or_ip",
            )
        )
    ],
)
def admin_faculty_selection_server_stop(
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    return trigger_faculty_server_stop(db, admin)
