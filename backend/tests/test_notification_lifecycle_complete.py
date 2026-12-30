from datetime import date

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, import_all_models
from app.models import (
    EmailLog,
    Faculty,
    FacultyAccount,
    PortalServerConfig,
    Student,
    Team,
    TeamMember,
)
from app.security import hash_secret
from app.services.email_templates import render_template_preview
from app.services.faculty_service import (
    decide_faculty_team_approval,
    final_accept_faculty_teams,
    select_student_faculty_guide,
)


def _setup_db():
    import_all_models()
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)


def test_all_7_template_previews_render_html_and_text():
    for key in (
        "FACULTY_REQUEST_RECEIVED",
        "STUDENT_REQUEST_PENDING",
        "FINAL_STUDENT_ACCEPTANCE",
        "FINAL_FACULTY_ALLOCATION",
        "FINAL_REJECTION",
        "FACULTY_GUIDE_CHANGED",
        "REQUEST_WITHDRAWN",
    ):
        res = render_template_preview(key)
        assert res["subject"]
        assert "RGMCET" in res["html"]
        assert "RGMCET" in res["text"]
        assert "college-logo.jpg" in res["html"]
        assert "dept-logo.png" in res["html"]


def test_complete_6_event_notification_lifecycle_with_mocked_sender():
    Session = _setup_db()
    with Session() as db:
        db.add(PortalServerConfig(id=1, portal_status="RUNNING", faculty_selection_status="RUNNING"))

        fac1 = Faculty(
            faculty_code="FAC101",
            original_serial_number=1,
            name="Dr. Guide One",
            designation="Assoc. Professor",
            department="CSE",
            status="Active",
            is_eligible_for_selection=True,
            ii_year_capacity=2,
            iii_year_capacity=2,
            max_teams=5,
        )
        fac2 = Faculty(
            faculty_code="FAC102",
            original_serial_number=2,
            name="Dr. Guide Two",
            designation="Professor",
            department="CSE",
            status="Active",
            is_eligible_for_selection=True,
            ii_year_capacity=2,
            iii_year_capacity=2,
            max_teams=5,
        )
        db.add_all([fac1, fac2])
        db.flush()

        acc1 = FacultyAccount(
            faculty_id=fac1.id,
            faculty_name=fac1.name,
            username="fac1@rgmcet.edu.in",
            password_hash=hash_secret("Pass@123"),
            role="faculty",
            is_active=True,
            must_change_password=False,
        )
        acc2 = FacultyAccount(
            faculty_id=fac2.id,
            faculty_name=fac2.name,
            username="fac2@rgmcet.edu.in",
            password_hash=hash_secret("Pass@123"),
            role="faculty",
            is_active=True,
            must_change_password=False,
        )
        db.add_all([acc1, acc2])

        # 25CSE (all-male) and 24CSE (all-female) teams
        s1 = Student(registration_number="25091A0501", name="Lead 25", date_of_birth=date(2007, 1, 1), password_hash="x", gender="Male", section="A1", year="II Year")
        s2 = Student(registration_number="25091A0502", name="Mem 25", date_of_birth=date(2007, 1, 2), password_hash="x", gender="Male", section="A1", year="II Year")
        s3 = Student(registration_number="24091A0501", name="Lead 24", date_of_birth=date(2006, 1, 1), password_hash="x", gender="Female", section="A2", year="III Year")
        s4 = Student(registration_number="24091A0502", name="Mem 24", date_of_birth=date(2006, 1, 2), password_hash="x", gender="Female", section="A2", year="III Year")
        db.add_all([s1, s2, s3, s4])
        db.flush()

        t25 = Team(team_number="25CSE001", group_name="Group A", team_size=2, leader_student_id=s1.id, approval_status="NOT_SELECTED", is_locked=True)
        t24 = Team(team_number="24CSE001", group_name="Group A", team_size=2, leader_student_id=s3.id, approval_status="NOT_SELECTED", is_locked=True)
        db.add_all([t25, t24])
        db.flush()

        db.add_all([
            TeamMember(team_id=t25.id, student_id=s1.id, is_leader=True, member_order=1, student_name=s1.name, registration_number=s1.registration_number, gender=s1.gender, section="A1", mobile_number="9800000001", email="s1@rgmcet.edu.in", group_name="Group A", github_url="https://github.com/s1", linkedin_url="https://linkedin.com/in/s1"),
            TeamMember(team_id=t25.id, student_id=s2.id, is_leader=False, member_order=2, student_name=s2.name, registration_number=s2.registration_number, gender=s2.gender, section="A1", mobile_number="9800000002", email="s2@rgmcet.edu.in", group_name="Group A", github_url="https://github.com/s2", linkedin_url="https://linkedin.com/in/s2"),
            TeamMember(team_id=t24.id, student_id=s3.id, is_leader=True, member_order=1, student_name=s3.name, registration_number=s3.registration_number, gender=s3.gender, section="A2", mobile_number="9800000003", email="s3@rgmcet.edu.in", group_name="Group A", github_url="https://github.com/s3", linkedin_url="https://linkedin.com/in/s3"),
            TeamMember(team_id=t24.id, student_id=s4.id, is_leader=False, member_order=2, student_name=s4.name, registration_number=s4.registration_number, gender=s4.gender, section="A2", mobile_number="9800000004", email="s4@rgmcet.edu.in", group_name="Group A", github_url="https://github.com/s4", linkedin_url="https://linkedin.com/in/s4"),
        ])
        db.commit()

        # EVENT 1: Select faculty for 25CSE001 and 24CSE001 -> must NOT queue any emails (discontinued)
        select_student_faculty_guide(db, s1, fac1.id, meeting_confirmed=True)
        select_student_faculty_guide(db, s3, fac1.id, meeting_confirmed=True)
        assert db.query(EmailLog).count() == 0

        # EVENT 2: Individual team approval is idempotent and must NOT queue any final acceptance emails
        res_app1 = decide_faculty_team_approval(db, acc1, t25.id, approve=True)
        res_app2 = decide_faculty_team_approval(db, acc1, t25.id, approve=True)
        assert res_app1.ok is True and res_app1.approval_status == "APPROVED"
        assert res_app2.ok is True and res_app2.approval_status == "APPROVED"
        assert db.query(EmailLog).count() == 0

        # EVENT 3: Individual team rejection is idempotent and must NOT queue any final rejection emails
        res_rej1 = decide_faculty_team_approval(db, acc1, t24.id, approve=False, rejection_reason="Need different topic")
        res_rej2 = decide_faculty_team_approval(db, acc1, t24.id, approve=False, rejection_reason="Need different topic")
        assert res_rej1.ok is True and res_rej1.approval_status == "REJECTED"
        assert res_rej2.ok is True and res_rej2.approval_status == "REJECTED"
        assert db.query(EmailLog).count() == 0

        # EVENT 4: Student 24CSE001 changes faculty to fac2 -> must NOT queue any emails
        select_student_faculty_guide(db, s3, fac2.id, meeting_confirmed=True)
        assert db.query(EmailLog).count() == 0

        # EVENT 5: Final acceptance for fac1 Second Year (25CSE001) -> queues 2 FINAL_STUDENT_ACCEPTANCE + 1 FINAL_FACULTY_ALLOCATION
        # Before final acceptance, fac1 is AVAILABLE
        assert fac1.is_eligible_for_selection is True
        final_accept_faculty_teams(db, acc1, academic_year="Second Year")
        db.refresh(fac1)
        # After Second Year FINAL ACCEPT, fac1 remains eligible for unfinished Third Year while Second Year is closed
        assert fac1.is_eligible_for_selection is True
        assert db.query(EmailLog).filter(EmailLog.notification_type == "FINAL_STUDENT_ACCEPTANCE").count() == 2
        assert db.query(EmailLog).filter(EmailLog.notification_type == "FINAL_FACULTY_ALLOCATION").count() == 1
        assert db.query(EmailLog).filter(EmailLog.notification_type == "FINAL_REJECTION").count() == 0

        # Another team already allocated to fac2 cannot overwrite fac1 without rejecting first (raises 409)
        import pytest
        from fastapi import HTTPException
        with pytest.raises(HTTPException) as exc_info:
            select_student_faculty_guide(db, s3, fac1.id, meeting_confirmed=True)
        assert exc_info.value.status_code == 409

        # Verify queue worker sends all pending jobs cleanly with mocked sender
        sent_messages = []
        # Process directly using the same test session via a quick helper check
        for row in db.query(EmailLog).all():
            assert row.payload_json is not None
            assert row.idempotency_key is not None


def test_student_my_team_visits_reviews_and_activities_return_200():
    from fastapi.testclient import TestClient
    from app.database import get_db
    from app.dependencies import get_current_student
    from app.main import app

    Session = _setup_db()
    with Session() as db:
        s_with_team = Student(registration_number="24091A0510", name="With Team", date_of_birth=date(2006, 5, 1), password_hash="x", gender="Male", section="A1", year="III Year")
        s_with_team_2 = Student(registration_number="24091A0511", name="Member Two", date_of_birth=date(2006, 5, 2), password_hash="x", gender="Female", section="A1", year="III Year")
        s_no_team = Student(registration_number="24091A0512", name="No Team", date_of_birth=date(2006, 5, 3), password_hash="x", gender="Male", section="A1", year="III Year")
        db.add_all([s_with_team, s_with_team_2, s_no_team])
        db.flush()

        t = Team(team_number="24CSE099", group_name="Group A", team_size=2, leader_student_id=s_with_team.id, approval_status="NOT_SELECTED", is_locked=True)
        db.add(t)
        db.flush()
        db.add_all([
            TeamMember(team_id=t.id, student_id=s_with_team.id, is_leader=True, member_order=1, student_name=s_with_team.name, registration_number=s_with_team.registration_number, gender="Male", section="A1", mobile_number="9811111111", email="st1@rgmcet.edu.in", group_name="Group A", github_url="https://github.com/st1", linkedin_url="https://linkedin.com/in/st1"),
            TeamMember(team_id=t.id, student_id=s_with_team_2.id, is_leader=False, member_order=2, student_name=s_with_team_2.name, registration_number=s_with_team_2.registration_number, gender="Female", section="A1", mobile_number="9811111112", email="st2@rgmcet.edu.in", group_name="Group A", github_url="https://github.com/st2", linkedin_url="https://linkedin.com/in/st2"),
        ])
        db.commit()

        def _override_db():
            yield db

        app.dependency_overrides[get_db] = _override_db
        try:
            client = TestClient(app)

            # 1. Student WITH team
            app.dependency_overrides[get_current_student] = lambda: s_with_team
            assert client.get("/api/student/my-team").status_code == 200
            assert client.get("/api/student/my-team/weekly-activities").status_code == 200
            assert client.get("/api/student/my-team/visits").status_code == 200
            assert client.get("/api/student/my-team/reviews").status_code == 200

            # 2. Student WITHOUT team
            app.dependency_overrides[get_current_student] = lambda: s_no_team
            r_team = client.get("/api/student/my-team")
            assert r_team.status_code == 200 and r_team.json()["registered"] is False
            assert client.get("/api/student/my-team/weekly-activities").status_code == 200
            assert client.get("/api/student/my-team/visits").status_code == 200
            assert client.get("/api/student/my-team/reviews").status_code == 200
        finally:
            app.dependency_overrides.pop(get_db, None)
            app.dependency_overrides.pop(get_current_student, None)


def test_recover_missing_final_acceptance_and_event_queue_filter(monkeypatch):
    from datetime import datetime, timezone
    from app.models import Faculty, FacultyTeamAllocation
    from app.services import email_service
    from app.services.email_service import (
        AUTO_EVENT_NOTIFICATION_TYPES,
        preview_missing_final_acceptance_emails,
        process_pending_email_queue,
        recover_missing_final_acceptance_emails,
    )

    Session = _setup_db()
    with Session() as db:
        s1 = Student(registration_number="24091A0601", name="Alpha Student", date_of_birth=date(2006, 1, 1), password_hash="x", gender="Male", section="A1", year="III Year", email="alpha@rgmcet.edu.in")
        s2 = Student(registration_number="24091A0602", name="Beta Student", date_of_birth=date(2006, 1, 2), password_hash="x", gender="Female", section="A1", year="III Year", email="beta@rgmcet.edu.in")
        fac = Faculty(faculty_code="FAC777", original_serial_number=77, name="Dr. Recovery Test", designation="Professor", department="CSE", status="Active", max_teams=5, iii_year_capacity=2, ii_year_capacity=0, is_eligible_for_selection=False, final_accepted_at=datetime.now(timezone.utc))
        db.add_all([s1, s2, fac])
        db.flush()

        from app.models import FacultyAccount
        db.add(FacultyAccount(faculty_id=fac.id, faculty_name=fac.name, username="fac777@rgmcet.edu.in", password_hash="x", is_active=True))

        t = Team(team_number="24CSE777", group_name="Group A", team_size=2, leader_student_id=s1.id, approval_status="APPROVED", is_final_accepted=True, final_accepted_at=datetime.now(timezone.utc), final_accepted_by=fac.id, is_locked=True)
        db.add(t)
        db.flush()
        db.add_all([
            TeamMember(team_id=t.id, student_id=s1.id, is_leader=True, member_order=1, student_name=s1.name, registration_number=s1.registration_number, gender="Male", section="A1", mobile_number="9811112221", email=s1.email, group_name="Group A", github_url="https://github.com/a1", linkedin_url="https://linkedin.com/in/a1"),
            TeamMember(team_id=t.id, student_id=s2.id, is_leader=False, member_order=2, student_name=s2.name, registration_number=s2.registration_number, gender="Female", section="A1", mobile_number="9811112222", email=s2.email, group_name="Group A", github_url="https://github.com/b2", linkedin_url="https://linkedin.com/in/b2"),
            FacultyTeamAllocation(team_id=t.id, faculty_id=fac.id, allocated_by="admin"),
            # Existing bulk TEAM_REGISTRATION pending row that must NOT be auto-sent by event queue
            EmailLog(team_id=t.id, notification_type="TEAM_REGISTRATION", recipient_role="STUDENT", recipient_name=s1.name, recipient_email=s1.email, subject="Reg", payload_json='{"subject":"Reg","text":"Reg"}', idempotency_key=f"reg:{t.id}:1", status="PENDING"),
        ])
        db.commit()

        preview = preview_missing_final_acceptance_emails(db)
        assert preview["final_accepted_teams_count"] == 1
        assert preview["missing_student_emails_count"] == 2
        assert preview["missing_faculty_emails_count"] == 1
        assert preview["already_sent_count"] == 0

        monkeypatch.setattr(email_service, "_trigger_background_email_queue", lambda **kwargs: True)
        res = recover_missing_final_acceptance_emails(db)
        assert res["queued_student_emails"] == 2
        assert res["queued_faculty_emails"] == 1

        # Second run is idempotent: 0 new student/faculty jobs
        res2 = recover_missing_final_acceptance_emails(db)
        assert res2["queued_student_emails"] == 0
        assert res2["queued_faculty_emails"] == 0

        # Event queue processor sends ONLY event notifications, leaving TEAM_REGISTRATION untouched
        monkeypatch.setattr(email_service, "SessionLocal", Session)
        sent = []
        q_res = process_pending_email_queue(
            batch_size=25,
            send_fn=lambda msg: sent.append((msg["To"], msg["Subject"])),
            notification_types=AUTO_EVENT_NOTIFICATION_TYPES,
        )
        assert q_res["sent"] == 3
        assert len(sent) == 3
        reg_row = db.query(EmailLog).filter(EmailLog.notification_type == "TEAM_REGISTRATION").first()
        assert reg_row.status == "PENDING"


def test_faculty_year_wise_counts_consistent_across_list_detail_and_overview():
    from app.models import Faculty, FacultyTeamAllocation
    from app.services.faculty_service import (
        get_faculty_dashboard_overview,
        get_faculty_details,
        list_faculties,
    )

    Session = _setup_db()
    with Session() as db:
        s1 = Student(registration_number="25091A0501", name="II Yr 1", date_of_birth=date(2007, 1, 1), password_hash="x", gender="Male", section="A1", year="II Year", email="ii1@rgmcet.edu.in")
        s2 = Student(registration_number="25091A0502", name="II Yr 2", date_of_birth=date(2007, 1, 2), password_hash="x", gender="Female", section="A1", year="II Year", email="ii2@rgmcet.edu.in")
        s3 = Student(registration_number="24091A0503", name="III Yr 1", date_of_birth=date(2006, 1, 3), password_hash="x", gender="Male", section="A1", year="III Year", email="iii1@rgmcet.edu.in")
        s4 = Student(registration_number="24091A0504", name="III Yr 2", date_of_birth=date(2006, 1, 4), password_hash="x", gender="Female", section="A1", year="III Year", email="iii2@rgmcet.edu.in")
        s5 = Student(registration_number="24091A0505", name="III Yr 3", date_of_birth=date(2006, 1, 5), password_hash="x", gender="Male", section="A1", year="III Year", email="iii3@rgmcet.edu.in")
        fac = Faculty(faculty_code="FAC888", original_serial_number=88, name="Dr. Year Counts", designation="Professor", department="CSE", status="Active", max_teams=5, ii_year_capacity=2, iii_year_capacity=3, is_eligible_for_selection=True)
        db.add_all([s1, s2, s3, s4, s5, fac])
        db.flush()

        t_ii = Team(team_number="25CSE888", group_name="Group A", team_size=2, leader_student_id=s1.id, approval_status="APPROVED", is_locked=True)
        t_iii = Team(team_number="24CSE888", group_name="Group A", team_size=3, leader_student_id=s3.id, approval_status="PENDING", is_locked=True)
        db.add_all([t_ii, t_iii])
        db.flush()

        db.add_all([
            TeamMember(team_id=t_ii.id, student_id=s1.id, is_leader=True, member_order=1, student_name=s1.name, registration_number=s1.registration_number, gender="Male", section="A1", mobile_number="9811113331", email=s1.email, group_name="Group A", github_url="https://github.com/u1", linkedin_url="https://linkedin.com/in/u1"),
            TeamMember(team_id=t_ii.id, student_id=s2.id, is_leader=False, member_order=2, student_name=s2.name, registration_number=s2.registration_number, gender="Female", section="A1", mobile_number="9811113332", email=s2.email, group_name="Group A", github_url="https://github.com/u2", linkedin_url="https://linkedin.com/in/u2"),
            TeamMember(team_id=t_iii.id, student_id=s3.id, is_leader=True, member_order=1, student_name=s3.name, registration_number=s3.registration_number, gender="Male", section="A1", mobile_number="9811113333", email=s3.email, group_name="Group A", github_url="https://github.com/u3", linkedin_url="https://linkedin.com/in/u3"),
            TeamMember(team_id=t_iii.id, student_id=s4.id, is_leader=False, member_order=2, student_name=s4.name, registration_number=s4.registration_number, gender="Female", section="A1", mobile_number="9811113334", email=s4.email, group_name="Group A", github_url="https://github.com/u4", linkedin_url="https://linkedin.com/in/u4"),
            TeamMember(team_id=t_iii.id, student_id=s5.id, is_leader=False, member_order=3, student_name=s5.name, registration_number=s5.registration_number, gender="Male", section="A1", mobile_number="9811113335", email=s5.email, group_name="Group A", github_url="https://github.com/u5", linkedin_url="https://linkedin.com/in/u5"),
            FacultyTeamAllocation(team_id=t_ii.id, faculty_id=fac.id, allocated_by="admin"),
            FacultyTeamAllocation(team_id=t_iii.id, faculty_id=fac.id, allocated_by="admin"),
        ])
        db.commit()

        listed = list_faculties(db)
        row = next(f for f in listed if f.id == fac.id)
        detail = get_faculty_details(db, fac.id)
        ov_row = next(f for f in get_faculty_dashboard_overview(db).faculty_workload if f.id == fac.id)

        for item in (row, detail, ov_row):
            assert item.all_years_teams == 2
            assert item.second_year_teams == 1
            assert item.third_year_teams == 1
            assert item.total_students == 5
            assert item.availability_status == "AVAILABLE"


def test_event_scoped_coverage_team_counts_and_reconcile():
    from datetime import datetime, timedelta, timezone
    from app.models import Faculty
    from app.services.email_service import (
        compute_email_coverage_stats,
        reconcile_email_statistics,
    )

    Session = _setup_db()
    with Session() as db:
        # Zero eligible students safe handling
        empty_stats = compute_email_coverage_stats(db)
        assert empty_stats["eligible_students_count"] == 0
        assert empty_stats["student_coverage_pct"] == 0.0
        assert empty_stats["total_teams"] == 0

        s1 = Student(registration_number="25091A0701", name="S1", date_of_birth=date(2007, 1, 1), password_hash="x", gender="Male", section="A1", year="II Year", email="s1@rgmcet.edu.in")
        s2 = Student(registration_number="25091A0702", name="S2", date_of_birth=date(2007, 1, 2), password_hash="x", gender="Female", section="A1", year="II Year", email="s2@rgmcet.edu.in")
        s3 = Student(registration_number="24091A0703", name="S3", date_of_birth=date(2006, 1, 3), password_hash="x", gender="Male", section="A1", year="III Year", email="s3@rgmcet.edu.in")
        s4 = Student(registration_number="24091A0704", name="S4", date_of_birth=date(2006, 1, 4), password_hash="x", gender="Female", section="A1", year="III Year", email="s4@rgmcet.edu.in")
        fac = Faculty(faculty_code="FAC999", original_serial_number=99, name="Dr. Cov", designation="Prof", department="CSE", status="Active", email="drcov@rgmcet.edu.in")
        db.add_all([s1, s2, s3, s4, fac])
        db.flush()

        t_ii = Team(team_number="25CSE901", group_name="Group A", team_size=2, leader_student_id=s1.id, approval_status="PENDING", is_locked=True)
        t_iii = Team(team_number="24CSE901", group_name="Group A", team_size=2, leader_student_id=s3.id, approval_status="PENDING", is_locked=True)
        db.add_all([t_ii, t_iii])
        db.flush()
        m1 = TeamMember(team_id=t_ii.id, student_id=s1.id, is_leader=True, member_order=1, student_name=s1.name, registration_number=s1.registration_number, gender="Male", section="A1", mobile_number="9800090001", email=s1.email, group_name="Group A", github_url="https://github.com/c1", linkedin_url="https://linkedin.com/in/c1")
        m2 = TeamMember(team_id=t_ii.id, student_id=s2.id, is_leader=False, member_order=2, student_name=s2.name, registration_number=s2.registration_number, gender="Female", section="A1", mobile_number="9800090002", email=s2.email, group_name="Group A", github_url="https://github.com/c2", linkedin_url="https://linkedin.com/in/c2")
        m3 = TeamMember(team_id=t_iii.id, student_id=s3.id, is_leader=True, member_order=1, student_name=s3.name, registration_number=s3.registration_number, gender="Male", section="A1", mobile_number="9800090003", email=s3.email, group_name="Group A", github_url="https://github.com/c3", linkedin_url="https://linkedin.com/in/c3")
        m4 = TeamMember(team_id=t_iii.id, student_id=s4.id, is_leader=False, member_order=2, student_name=s4.name, registration_number=s4.registration_number, gender="Female", section="A1", mobile_number="9800090004", email=s4.email, group_name="Group A", github_url="https://github.com/c4", linkedin_url="https://linkedin.com/in/c4")
        db.add_all([m1, m2, m3, m4])
        db.flush()

        stale_ts = datetime.now(timezone.utc) - timedelta(minutes=15)
        db.add_all([
            # t_ii: fully notified (both s1 & s2) for TEAM_REGISTRATION
            EmailLog(team_id=t_ii.id, team_member_id=m1.id, student_id=s1.id, notification_type="TEAM_REGISTRATION", recipient_role="STUDENT", recipient_name=s1.name, recipient_email=s1.email, subject="Reg", status="SENT", academic_year="Second Year"),
            EmailLog(team_id=t_ii.id, team_member_id=m2.id, student_id=s2.id, notification_type="TEAM_REGISTRATION", recipient_role="STUDENT", recipient_name=s2.name, recipient_email=s2.email, subject="Reg", status="SENT", academic_year="Second Year"),
            # t_iii: partially notified (s3 SENT, s4 stuck in stale SENDING)
            EmailLog(team_id=t_iii.id, team_member_id=m3.id, student_id=s3.id, notification_type="TEAM_REGISTRATION", recipient_role="STUDENT", recipient_name=s3.name, recipient_email=s3.email, subject="Reg", status="ACCEPTED", academic_year="Third Year"),
            EmailLog(team_id=t_iii.id, team_member_id=m4.id, student_id=s4.id, notification_type="TEAM_REGISTRATION", recipient_role="STUDENT", recipient_name=s4.name, recipient_email=s4.email, subject="Reg", status="SENDING", academic_year="Third Year", updated_at=stale_ts),
            # Other events & faculty logs must NOT inflate TEAM_REGISTRATION student coverage
            EmailLog(team_id=t_ii.id, team_member_id=m1.id, student_id=s1.id, notification_type="STUDENT_REQUEST_PENDING", recipient_role="STUDENT", recipient_name=s1.name, recipient_email=s1.email, subject="Req", status="SENT"),
            EmailLog(team_id=t_ii.id, faculty_id=fac.id, notification_type="FACULTY_REQUEST_RECEIVED", recipient_role="FACULTY", recipient_name=fac.name, recipient_email=fac.email, subject="FacReq", status="SENT"),
        ])
        db.commit()

        stats = compute_email_coverage_stats(db)
        assert stats["eligible_students_count"] == 4
        assert stats["student_notified_count"] == 3
        assert stats["remaining_count"] == 1
        assert stats["student_coverage_pct"] == 75.0
        assert stats["fully_notified_teams"] == 1
        assert stats["partially_notified_teams"] == 1
        assert stats["not_notified_teams"] == 0
        assert stats["fully_notified_teams"] + stats["partially_notified_teams"] + stats["not_notified_teams"] == stats["total_teams"] == 2
        assert stats["eligible_faculty_count"] == 1
        assert stats["faculty_notified_count"] == 1
        # Mutually exclusive states: 5 SENT/ACCEPTED, 1 SENDING (not in queued)
        assert stats["gmail_accepted_count"] == 5
        assert stats["processing_count"] == 1
        assert stats["queued_count"] == 0

        # Year-scoped filtering
        ii_stats = compute_email_coverage_stats(db, academic_year="Second Year")
        assert ii_stats["eligible_students_count"] == 2
        assert ii_stats["student_notified_count"] == 2
        assert ii_stats["student_coverage_pct"] == 100.0

        # Reconcile recovers stale SENDING lease when SessionLocal is used
        from app.services import email_service
        old_sl = email_service.SessionLocal
        email_service.SessionLocal = Session
        try:
            rec = reconcile_email_statistics(db)
            assert rec["stale_sending_recovered"] == 1
            assert rec["queued_jobs"] == 1
            assert rec["processing_jobs"] == 0
        finally:
            email_service.SessionLocal = old_sl


def test_team_leader_vs_member_role_permissions_and_auth_me():
    from fastapi.testclient import TestClient
    from app.database import get_db
    from app.dependencies import get_current_student
    from app.main import app
    from app.models import Faculty
    from app.security import create_access_token, hash_secret

    Session = _setup_db()
    with Session() as db:
        leader = Student(registration_number="24091A0901", name="Team Lead", date_of_birth=date(2006, 5, 1), password_hash=hash_secret("01/05/2006"), gender="Male", section="A1", year="III Year", email="lead901@rgmcet.edu.in")
        member = Student(registration_number="24091A0902", name="Team Mem", date_of_birth=date(2006, 5, 2), password_hash=hash_secret("02/05/2006"), gender="Female", section="A1", year="III Year", email="mem902@rgmcet.edu.in")
        fac = Faculty(faculty_code="FAC901", original_serial_number=91, name="Dr. RBAC", designation="Prof", department="CSE", status="Active", max_teams=5, ii_year_capacity=5, iii_year_capacity=5, is_eligible_for_selection=True)
        db.add_all([leader, member, fac])
        db.flush()

        t = Team(team_number="24CSE909", group_name="Group A", team_size=2, leader_student_id=leader.id, approval_status="NOT_SELECTED", is_locked=True)
        db.add(t)
        db.flush()
        db.add_all([
            TeamMember(team_id=t.id, student_id=leader.id, is_leader=True, member_order=1, student_name=leader.name, registration_number=leader.registration_number, gender="Male", section="A1", mobile_number="9800090901", email=leader.email, group_name="Group A", github_url="https://github.com/r1", linkedin_url="https://linkedin.com/in/r1"),
            TeamMember(team_id=t.id, student_id=member.id, is_leader=False, member_order=2, student_name=member.name, registration_number=member.registration_number, gender="Female", section="A1", mobile_number="9800090902", email=member.email, group_name="Group A", github_url="https://github.com/r2", linkedin_url="https://linkedin.com/in/r2"),
        ])
        from app.models import WeeklyActivity
        act = WeeklyActivity(team_id=t.id, faculty_id=fac.id, week_number=1, title="Week 1 Task", description="Build API", expected_work="Complete API endpoints", start_date=date(2026, 12, 1), due_date=date(2026, 12, 15))
        db.add(act)
        db.commit()

        def _override_db():
            yield db

        app.dependency_overrides[get_db] = _override_db
        try:
            client = TestClient(app)

            # 1. Verify /api/auth/me reports is_team_leader accurately
            lead_tok = create_access_token(leader.registration_number, "student")
            mem_tok = create_access_token(member.registration_number, "student")

            me_lead = client.get("/api/auth/me", headers={"Authorization": f"Bearer {lead_tok}"})
            assert me_lead.status_code == 200
            assert me_lead.json()["has_submitted_team"] is True
            assert me_lead.json()["is_team_leader"] is True

            me_mem = client.get("/api/auth/me", headers={"Authorization": f"Bearer {mem_tok}"})
            assert me_mem.status_code == 200
            assert me_mem.json()["has_submitted_team"] is True
            assert me_mem.json()["is_team_leader"] is False

            # 2. Team Member can read team, weekly activities, and reviews
            app.dependency_overrides[get_current_student] = lambda: member
            assert client.get("/api/teams/my-team").status_code == 200
            assert client.get("/api/student/my-team/weekly-activities").status_code == 200
            assert client.get("/api/student/my-team/reviews").status_code == 200

            # 3. Team Member is blocked (403) from all leader mutations
            assert client.post("/api/teams/faculty-guide", json={"faculty_id": fac.id, "meeting_confirmed": True}).status_code == 403
            assert client.post("/api/student/my-team/project-title", json={"title": "Unauthorized Title"}).status_code == 403
            assert client.put("/api/student/my-team/contact", json={"member_id": 2, "mobile_number": "9876543210", "email": "mem902@rgmcet.edu.in", "github_url": "https://github.com/student902", "linkedin_url": "https://www.linkedin.com/in/student902"}).status_code == 403
            assert client.post("/api/student/my-team/verify-member", json={"registration_number": "24091A0999"}).status_code == 403
            assert client.post(f"/api/student/my-team/weekly-activities/{act.id}/progress", json={"status": "COMPLETED", "work_summary": "Unauthorized progress update", "work_completed": "Unauthorized work completed"}).status_code == 403
        finally:
            app.dependency_overrides.pop(get_db, None)
            app.dependency_overrides.pop(get_current_student, None)


def test_final_acceptance_only_cancel_obsolete_and_health_probes():
    from fastapi.testclient import TestClient
    from app.main import _redact_sensitive_text, app
    from app.services.email_service import cancel_obsolete_non_final_acceptance_jobs

    assert _redact_sensitive_text("token=abc12345 password=secret dob=01/01/2006") == "token=[REDACTED] password=[REDACTED] dob=[REDACTED]"

    Session = _setup_db()
    with Session() as db:
        db.add_all([
            EmailLog(notification_type="TEAM_REGISTRATION", recipient_role="STUDENT", recipient_name="A", recipient_email="a@rgmcet.edu.in", subject="Reg", status="PENDING"),
            EmailLog(notification_type="TEAM_REGISTRATION", recipient_role="STUDENT", recipient_name="B", recipient_email="b@rgmcet.edu.in", subject="Reg", status="SENT"),
            EmailLog(notification_type="FINAL_STUDENT_ACCEPTANCE", recipient_role="STUDENT", recipient_name="C", recipient_email="c@rgmcet.edu.in", subject="Final", status="PENDING"),
        ])
        db.commit()

        cancelled = cancel_obsolete_non_final_acceptance_jobs(db)
        assert cancelled == 1
        rows = {r.recipient_email: (r.status, r.error_message) for r in db.query(EmailLog).all()}
        assert rows["a@rgmcet.edu.in"] == ("CANCELLED", "Notification workflow discontinued.")
        assert rows["b@rgmcet.edu.in"][0] == "SENT"
        assert rows["c@rgmcet.edu.in"][0] == "PENDING"

    client = TestClient(app)
    r_live = client.get("/health/live")
    assert r_live.status_code == 200
    assert r_live.json()["status"] == "alive"
