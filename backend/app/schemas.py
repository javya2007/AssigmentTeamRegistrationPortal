from datetime import date, datetime
from decimal import Decimal
import re
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from app.services.validation import (
    DOB_REGEX,
    DUPLICATE_EMAIL_MESSAGE,
    DUPLICATE_MOBILE_MESSAGE,
    EMAIL_REGEX,
    GITHUB_REGEX,
    LINKEDIN_REGEX,
    MOBILE_REGEX,
    REG_NO_REGEX,
    TERMS_VERSION,
    VALID_GENDERS,
    VALID_SECTIONS,
    build_terms_confirmation_text,
    get_group_for_section,
    is_valid_email,
    is_valid_github_profile_url,
    is_valid_linkedin_profile_url,
    is_valid_student_name,
    normalize_email,
    normalize_github_url,
    normalize_linkedin_url,
    normalize_mobile,
    normalize_name,
    normalize_reg_no,
    parse_dob_ddmmyyyy,
    validate_cgpa_value,
)


class StudentLoginRequest(BaseModel):
    registration_number: str = Field(..., min_length=4, max_length=32)
    password: str = Field(..., min_length=4, max_length=128)

    @field_validator("password")
    @classmethod
    def trim_password(cls, v: str) -> str:
        return v.strip()

    @field_validator("registration_number")
    @classmethod
    def clean_reg_no(cls, v: str) -> str:
        reg = normalize_reg_no(v)
        if not REG_NO_REGEX.match(reg):
            raise ValueError(
                "Enter a valid 10-character registration number (e.g., 24091A0501)."
            )
        return reg


class AdminLoginRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=80)
    password: str = Field(..., min_length=4, max_length=128)

    @field_validator("username")
    @classmethod
    def strip_username(cls, v: str) -> str:
        return v.strip()


class AuthUserResponse(BaseModel):
    role: Literal["student", "admin", "faculty"]
    user_id: int
    identifier: str
    name: str
    has_submitted_team: bool = False
    is_team_leader: bool = False
    must_change_password: bool = False
    faculty_id: int | None = None


class FacultyLoginRequest(BaseModel):
    username: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=4, max_length=128)

    @field_validator("username")
    @classmethod
    def validate_faculty_username(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if not cleaned.endswith("@rgmcet.edu.in") or not is_valid_email(cleaned):
            raise ValueError("Faculty username must be a valid @rgmcet.edu.in address.")
        return cleaned


class FacultyChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=4, max_length=128)
    new_password: str = Field(..., min_length=8, max_length=128)
    confirm_password: str = Field(..., min_length=8, max_length=128)

    @model_validator(mode="after")
    def validate_passwords(self):
        if self.new_password != self.confirm_password:
            raise ValueError("New password and confirm password do not match.")
        if self.new_password == self.current_password:
            raise ValueError("New password must be different from your current password.")
        if self.new_password == "rgm@123":
            raise ValueError("Please choose a personal password instead of the initial temporary password.")
        return self


class StudentProfileResponse(BaseModel):
    id: int
    registration_number: str
    name: str
    is_password_set: bool
    gender: str | None = None
    mobile_number: str | None = None
    email: str | None = None
    cgpa: float | None = None
    cgpa_display: str = "Not Available"
    branch: str | None = None
    year: str | None = None
    section: str | None = None
    group_name: str | None = None
    has_submitted_team: bool = False
    team_number: str | None = None
    is_team_leader: bool = False


class StudentMyTeamStatusResponse(BaseModel):
    registered: bool
    is_leader: bool = False
    team: "TeamResponse | None" = None


class TeamContactUpdateRequest(BaseModel):
    member_id: int | None = Field(default=None, ge=1)
    mobile_number: str = Field(..., min_length=10, max_length=20)
    email: str = Field(..., min_length=5, max_length=255)
    github_url: str = Field(..., min_length=10, max_length=500)
    linkedin_url: str = Field(..., min_length=10, max_length=500)

    @field_validator("mobile_number")
    @classmethod
    def check_mobile(cls, v: str) -> str:
        cleaned = normalize_mobile(v)
        if not MOBILE_REGEX.match(cleaned):
            raise ValueError("Enter a valid 10-digit Indian mobile number starting with 6-9.")
        return cleaned

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        cleaned = normalize_email(v)
        if not EMAIL_REGEX.match(cleaned):
            raise ValueError("Enter a valid email address.")
        return cleaned

    @field_validator("github_url")
    @classmethod
    def check_github(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned.lower().startswith(("http://", "https://")):
            cleaned = f"https://{cleaned}"
        if cleaned.lower().startswith("http://"):
            cleaned = "https://" + cleaned[7:]
        if not GITHUB_REGEX.match(cleaned):
            raise ValueError("Enter a valid GitHub profile URL (https://github.com/username).")
        return cleaned

    @field_validator("linkedin_url")
    @classmethod
    def check_linkedin(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned.lower().startswith(("http://", "https://")):
            cleaned = f"https://{cleaned}"
        if cleaned.lower().startswith("http://"):
            cleaned = "https://" + cleaned[7:]
        if not LINKEDIN_REGEX.match(cleaned):
            raise ValueError("Enter a valid LinkedIn profile URL (https://www.linkedin.com/in/username).")
        return cleaned


class VerifyMemberRequest(BaseModel):
    registration_number: str = Field(..., min_length=4, max_length=32)
    student_name: str | None = Field(default=None, max_length=150)
    expected_group: str | None = None

    @field_validator("registration_number")
    @classmethod
    def clean_reg(cls, v: str) -> str:
        reg = normalize_reg_no(v)
        if not REG_NO_REGEX.match(reg):
            raise ValueError(
                "Enter a valid 10-character registration number (e.g., 24091A0501)."
            )
        return reg

    @field_validator("student_name")
    @classmethod
    def clean_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = normalize_name(v)
        return cleaned or None


class CheckContactRequest(BaseModel):
    registration_number: str | None = Field(default=None, max_length=32)
    email: str | None = Field(default=None, max_length=255)
    mobile_number: str | None = Field(default=None, max_length=25)

    @field_validator("registration_number")
    @classmethod
    def clean_reg_no(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        return normalize_reg_no(v)


class CheckContactResponse(BaseModel):
    email_available: bool = True
    email_message: str | None = None
    mobile_available: bool = True
    mobile_message: str | None = None


class VerifyMemberResponse(BaseModel):
    valid: bool
    message: str
    registration_number: str
    student_name: str | None = None
    preloaded_section: str | None = None
    preloaded_group: str | None = None
    preloaded_gender: str | None = None
    preloaded_cgpa: float | None = None
    preloaded_cgpa_display: str | None = None
    preloaded_branch: str | None = None
    preloaded_year: str | None = None
    preloaded_mobile_number: str | None = None
    preloaded_email: str | None = None
    already_registered: bool = False
    not_found: bool = False


class TeamMemberInput(BaseModel):
    student_name: str | None = Field(default=None, max_length=150)
    registration_number: str = Field(..., min_length=4, max_length=32)
    gender: Literal["Male", "Female"] | None = None
    mobile_number: str = Field(..., min_length=10, max_length=20)
    email: EmailStr
    cgpa: Decimal | None = Field(default=None, ge=Decimal("0.00"), le=Decimal("10.00"))
    branch: str | None = Field(default=None, max_length=40)
    year: str | None = Field(default=None, max_length=20)
    section: str | None = Field(default=None, max_length=10)
    github_url: str = Field(..., min_length=10, max_length=500)
    linkedin_url: str = Field(..., min_length=10, max_length=500)

    @field_validator("student_name")
    @classmethod
    def clean_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        name = normalize_name(v)
        if not name:
            return None
        if not is_valid_student_name(name):
            raise ValueError(
                "Student name must contain valid alphabetic characters (letters, spaces, ., ', -)."
            )
        return name

    @field_validator("registration_number")
    @classmethod
    def clean_reg(cls, v: str) -> str:
        reg = normalize_reg_no(v)
        if not REG_NO_REGEX.match(reg):
            raise ValueError(
                "Enter a valid 10-character registration number (e.g., 24091A0501)."
            )
        return reg

    @field_validator("gender")
    @classmethod
    def validate_gender(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if v not in VALID_GENDERS:
            raise ValueError("Gender must be Male or Female.")
        return v

    @field_validator("mobile_number")
    @classmethod
    def validate_mobile(cls, v: str) -> str:
        cleaned = normalize_mobile(v)
        if not MOBILE_REGEX.match(cleaned):
            raise ValueError(
                "Enter a valid 10-digit Indian mobile number starting with 6, 7, 8, or 9."
            )
        return cleaned

    @field_validator("email")
    @classmethod
    def lower_email(cls, v: EmailStr) -> str:
        cleaned = normalize_email(str(v))
        if not is_valid_email(cleaned):
            raise ValueError("Enter a valid email address.")
        return cleaned

    @field_validator("cgpa")
    @classmethod
    def validate_cgpa(cls, v: Decimal | None) -> Decimal | None:
        if v is None:
            return None
        return validate_cgpa_value(v)

    @field_validator("section")
    @classmethod
    def validate_section(cls, v: str | None) -> str | None:
        if v is None or not str(v).strip():
            return None
        sec = v.strip().upper()
        if sec not in VALID_SECTIONS:
            raise ValueError("Section must be one of A1, A2, A3, A4, A5, A6.")
        return sec

    @field_validator("github_url")
    @classmethod
    def validate_github(cls, v: str) -> str:
        url = normalize_github_url(v)
        if not is_valid_github_profile_url(url):
            raise ValueError(
                "GitHub profile URL must be a valid https://github.com/<username> link (repositories and websites are not allowed)."
            )
        return url

    @field_validator("linkedin_url")
    @classmethod
    def validate_linkedin(cls, v: str) -> str:
        url = normalize_linkedin_url(v)
        if not is_valid_linkedin_profile_url(url):
            raise ValueError(
                "LinkedIn profile URL must be a valid https://www.linkedin.com/in/<username>/ link."
            )
        return url


class TeamSubmitRequest(BaseModel):
    team_number: str | None = Field(default=None, max_length=20)
    faculty_id: int | None = Field(default=None, ge=1)
    team_size: int = Field(..., ge=2, le=4)
    members: list[TeamMemberInput]
    terms_accepted: bool
    terms_version: str | None = None
    confirmation_text: str | None = None

    @field_validator("team_number")
    @classmethod
    def validate_optional_team_number(cls, v: str | None) -> str | None:
        if v is None or not str(v).strip():
            return None
        cleaned = str(v).strip().upper()
        if not re.match(r"^[0-9]{2}[A-Z]{2,6}[0-9]{3,}$", cleaned):
            raise ValueError(
                "Team ID must match format YY<DEPT>### (e.g., 24CSE001 or 25CSE001)."
            )
        return cleaned

    @model_validator(mode="after")
    def validate_team_shape(self) -> "TeamSubmitRequest":
        if len(self.members) != self.team_size:
            raise ValueError(
                f"Expected {self.team_size} members, but received {len(self.members)}."
            )
        if self.terms_accepted is not True:
            raise ValueError(
                "Please accept the Terms & Conditions applicable to your selected team size before proceeding."
            )
        if (
            self.terms_version is not None
            and self.terms_version.strip() != TERMS_VERSION
        ):
            raise ValueError(
                "Terms & Conditions version is outdated. Please review and accept the current terms."
            )
        expected_confirmation = build_terms_confirmation_text(self.team_size)
        if (
            self.confirmation_text is not None
            and self.confirmation_text.strip() != expected_confirmation
        ):
            raise ValueError(
                "Terms & Conditions acceptance does not match the selected team size. Please review and accept again."
            )
        reg_numbers = [m.registration_number for m in self.members]
        if len(set(reg_numbers)) != len(reg_numbers):
            raise ValueError(
                "Duplicate registration numbers are not allowed within a team."
            )
        emails = [normalize_email(m.email) for m in self.members if m.email]
        if len(set(emails)) != len(emails):
            raise ValueError(DUPLICATE_EMAIL_MESSAGE)
        mobiles = [normalize_mobile(m.mobile_number) for m in self.members if m.mobile_number]
        if len(set(mobiles)) != len(mobiles):
            raise ValueError(DUPLICATE_MOBILE_MESSAGE)
        github_urls = [m.github_url.lower() for m in self.members if m.github_url]
        if len(set(github_urls)) != len(github_urls):
            raise ValueError(
                "Duplicate GitHub profile URLs are not allowed within a team."
            )
        linkedin_urls = [m.linkedin_url.lower() for m in self.members if m.linkedin_url]
        if len(set(linkedin_urls)) != len(linkedin_urls):
            raise ValueError(
                "Duplicate LinkedIn profile URLs are not allowed within a team."
            )
        return self


class TeamMemberResponse(BaseModel):
    id: int
    member_order: int
    is_leader: bool
    student_name: str
    registration_number: str
    gender: str
    mobile_number: str
    email: str
    cgpa: float | None = None
    cgpa_display: str = "Not Available"
    branch: str | None = None
    year: str | None = None
    section: str
    group_name: str
    github_url: str
    linkedin_url: str


class TermsAcceptanceResponse(BaseModel):
    accepted: bool
    confirmation_text: str
    accepted_at: datetime


class EmailLogItem(BaseModel):
    id: int
    team_id: int | None = None
    team_number: str | None = None
    team_member_id: int | None = None
    faculty_id: int | None = None
    recipient_role: str = "STUDENT"
    academic_year: str | None = None
    team_size: int | None = None
    notification_type: str = "TEAM_REGISTRATION"
    approval_decision: str | None = None
    recipient_name: str
    recipient_email: str
    subject: str
    primary_provider: str = "GMAIL_API"
    fallback_provider: str | None = None
    provider_used: str | None = None
    provider_message_id: str | None = None
    status: str
    attempts: int
    error_message: str | None = None
    sent_at: datetime | None = None
    delivered_at: datetime | None = None
    last_webhook_event_type: str | None = None
    last_webhook_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime


class EmailDeliverySummary(BaseModel):
    total_recipients: int
    sent_count: int
    accepted_count: int = 0
    delivered_count: int = 0
    failed_count: int
    pending_count: int


class TeamEmailRetryResponse(BaseModel):
    team_id: int
    team_number: str
    total_recipients: int
    attempted_now: int
    sent_now: int
    failed_now: int
    skipped_already_sent: int
    total_sent: int
    total_failed: int
    total_pending: int


class BulkEmailRetryResponse(BaseModel):
    teams_processed: int
    sent_now: int
    failed_now: int
    skipped_already_sent: int


class BulkEmailPreviewResponse(BaseModel):
    total_registered_students: int
    valid_email_addresses: int
    duplicate_addresses: int
    missing_addresses: int
    already_sent_count: int
    eligible_recipients: int


class FinalAcceptanceRecoveryPreviewResponse(BaseModel):
    final_accepted_teams_count: int
    missing_student_emails_count: int
    missing_faculty_emails_count: int
    pending_existing_count: int
    already_sent_count: int
    total_to_process: int


class FinalAcceptanceRecoveryResponse(BaseModel):
    ok: bool = True
    final_accepted_teams_count: int
    queued_student_emails: int
    queued_faculty_emails: int
    pending_existing_count: int
    already_sent_count: int
    queue_triggered: bool = False
    message: str


class EmailReconciliationReportResponse(BaseModel):
    ok: bool = True
    stale_sending_recovered: int = 0
    total_email_jobs: int = 0
    gmail_accepted_jobs: int = 0
    queued_jobs: int = 0
    processing_jobs: int = 0
    retry_scheduled_jobs: int = 0
    failed_jobs: int = 0
    duplicate_logical_jobs: int = 0
    legacy_accepted_status_count: int = 0
    missing_final_acceptance_students: int = 0
    missing_final_acceptance_faculty: int = 0
    eligible_students_total: int = 0
    team_reg_notified_students: int = 0
    team_reg_remaining_students: int = 0
    message: str


class AdminEmailOverviewResponse(BaseModel):
    total_emails: int
    eligible_students_count: int = 0
    sent_count: int
    accepted_count: int = 0
    delivered_count: int = 0
    bounced_count: int = 0
    complained_count: int = 0
    retry_count: int = 0
    failed_count: int
    pending_count: int
    sending_count: int = 0
    total_registered_students: int = 0
    valid_email_addresses: int = 0
    missing_email_addresses: int = 0
    invalid_email_addresses: int = 0
    duplicate_addresses: int = 0
    remaining_count: int = 0
    total_teams: int = 0
    teams_notified_count: int = 0
    fully_notified_teams: int = 0
    partially_notified_teams: int = 0
    not_notified_teams: int = 0
    coverage_event: str = "TEAM_REGISTRATION"
    coverage_academic_year: str | None = None
    student_notified_count: int = 0
    student_coverage_pct: float = 0.0
    eligible_faculty_count: int = 0
    faculty_notified_count: int = 0
    faculty_remaining_count: int = 0
    faculty_coverage_pct: float = 0.0
    queued_count: int = 0
    processing_count: int = 0
    retry_scheduled_count: int = 0
    cancelled_count: int = 0
    unknown_outcome_count: int = 0
    gmail_accepted_count: int = 0
    paused_due_to_quota: bool = False
    quota_pause_reason: str | None = None
    total: int = 0
    page: int = 1
    page_size: int = 25
    total_pages: int = 1
    resend_status: str = "UNCONFIGURED"
    has_resend_api_key: bool = False
    has_webhook_secret: bool = False
    sender_email: str | None = None
    sender_domain: str | None = None
    reply_to_email: str | None = None
    domain_verification_warning: str | None = None
    primary_provider: str = "RESEND"
    last_successful_at: datetime | None = None
    logs: list[EmailLogItem]


class EmailConfigStatusResponse(BaseModel):
    sender_email: str | None = None
    sender_name: str = "Assignment Team Registration Portal"
    sender_domain: str | None = None
    reply_to_email: str | None = None
    has_resend_api_key: bool = False
    has_webhook_secret: bool = False
    primary_provider: Literal["GMAIL_API", "RESEND"] = "GMAIL_API"
    resend_status: str = "UNCONFIGURED"
    config_status: str = "UNCONFIGURED"
    domain_verification_warning: str | None = None
    source: str = "environment"
    updated_at: datetime | None = None


class EmailConfigUpdateRequest(BaseModel):
    sender_email: str | None = Field(default=None, max_length=255)
    sender_name: str | None = Field(default=None, max_length=255)
    reply_to_email: str | None = Field(default=None, max_length=255)
    resend_api_key: str | None = Field(default=None, max_length=500)

    @field_validator("resend_api_key")
    @classmethod
    def validate_resend_key(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        cleaned = v.strip()
        if not cleaned.startswith("re_"):
            raise ValueError("Resend API key must start with 're_'.")
        return cleaned

    @field_validator("sender_email")
    @classmethod
    def validate_sender_email(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        cleaned = v.strip().lower()
        if not EMAIL_REGEX.match(cleaned):
            raise ValueError("Enter a valid sender email address.")
        domain = cleaned.rsplit("@", 1)[1].lower()
        if domain in {"gmail.com", "googlemail.com"}:
            raise ValueError(
                "Gmail addresses (@gmail.com) cannot be used as the Resend sender address. "
                "Use an address on your verified Resend domain, and put your Gmail address in Reply-To."
            )
        return cleaned

    @field_validator("reply_to_email")
    @classmethod
    def validate_reply_to_email(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        cleaned = v.strip().lower()
        if not EMAIL_REGEX.match(cleaned):
            raise ValueError("Enter a valid Reply-To email address.")
        return cleaned


class ResendTestRequest(BaseModel):
    recipient_email: EmailStr | None = None


class ResendTestResponse(BaseModel):
    ok: bool
    message: str
    test_email_sent: bool = False
    recipient_email: str | None = None
    provider_message_id: str | None = None


class ResendVerifyResponse(BaseModel):
    ok: bool
    message: str
    resend_configured: bool = False
    has_resend_api_key: bool = False
    has_webhook_secret: bool = False
    sender_email: str | None = None
    reply_to_email: str | None = None


class TeamClearResponse(BaseModel):
    cleared_team_number: str
    group_name: str
    released_students: list[str]
    message: str


class ClearAllTeamsResponse(BaseModel):
    cleared_teams_count: int
    cleared_allocations_count: int
    released_students_count: int
    message: str


class TeamResponse(BaseModel):
    id: int
    team_number: str
    group_name: str
    academic_year: str = "Unclassified"
    is_known_academic_year: bool = True
    academic_year_note: str | None = None
    team_size: int
    leader_name: str
    leader_registration_number: str
    allocated_faculty_id: int | None = None
    allocated_faculty_name: str | None = None
    allocated_faculty_code: str | None = None
    allocated_faculty_email: str | None = None
    is_locked: bool
    approval_status: str = "PENDING"
    approved_at: datetime | None = None
    rejected_at: datetime | None = None
    rejection_reason: str | None = None
    is_final_accepted: bool = False
    final_accepted_at: datetime | None = None
    submitted_at: datetime
    updated_at: datetime | None = None
    updated_by: str | None = None
    project_title: "ProjectTitleSummary | None" = None
    members: list[TeamMemberResponse]
    terms_acceptance: TermsAcceptanceResponse | None = None
    email_logs: list[EmailLogItem] = []
    email_summary: EmailDeliverySummary | None = None


class AdminStudentCreateRequest(BaseModel):
    registration_number: str = Field(..., min_length=4, max_length=32)
    name: str = Field(..., min_length=2, max_length=150)
    date_of_birth: str = Field(..., min_length=10, max_length=10)
    gender: Literal["Male", "Female"] | None = None
    mobile_number: str | None = None
    email: EmailStr | None = None
    cgpa: Decimal | None = None
    branch: str | None = None
    year: str | None = None
    section: str | None = None
    group_name: Literal["A", "B"] | None = None

    @field_validator("registration_number")
    @classmethod
    def clean_reg(cls, v: str) -> str:
        reg = normalize_reg_no(v)
        if not REG_NO_REGEX.match(reg):
            raise ValueError(
                "Enter a valid 10-character registration number (e.g., 24091A0501)."
            )
        return reg

    @field_validator("name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        name = normalize_name(v)
        if not is_valid_student_name(name):
            raise ValueError(
                "Student name must contain valid alphabetic characters (letters, spaces, ., ', -)."
            )
        return name

    @field_validator("date_of_birth")
    @classmethod
    def validate_dob(cls, v: str) -> str:
        if not DOB_REGEX.match(v.strip()):
            raise ValueError("Date of birth must be in DD/MM/YYYY format.")
        parse_dob_ddmmyyyy(v.strip())
        return v.strip()

    @field_validator("mobile_number")
    @classmethod
    def clean_mobile(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        cleaned = normalize_mobile(v)
        if not MOBILE_REGEX.match(cleaned):
            raise ValueError(
                "Enter a valid 10-digit Indian mobile number starting with 6, 7, 8, or 9."
            )
        return cleaned

    @field_validator("email")
    @classmethod
    def clean_email(cls, v: EmailStr | None) -> str | None:
        if v is None:
            return None
        cleaned = normalize_email(str(v))
        if not cleaned:
            return None
        if not is_valid_email(cleaned):
            raise ValueError("Enter a valid email address.")
        return cleaned

    @field_validator("cgpa")
    @classmethod
    def clean_cgpa(cls, v: Decimal | None) -> Decimal | None:
        if v is None:
            return None
        return validate_cgpa_value(v)

    @field_validator("section")
    @classmethod
    def clean_section(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        sec = v.strip().upper()
        if sec not in VALID_SECTIONS:
            raise ValueError("Section must be one of A1, A2, A3, A4, A5, A6.")
        return sec

    @model_validator(mode="after")
    def validate_section_group_consistency(self) -> "AdminStudentCreateRequest":
        if self.section and self.group_name:
            sec_group = get_group_for_section(self.section)
            expected_group = "Group A" if self.group_name == "A" else "Group B"
            if sec_group != expected_group:
                raise ValueError(
                    f"Section {self.section} belongs to {sec_group}, which conflicts with Group {self.group_name}."
                )
        return self


class AdminStudentListItem(BaseModel):
    id: int
    registration_number: str
    name: str
    date_of_birth: date
    is_password_set: bool
    gender: str | None = None
    mobile_number: str | None = None
    email: str | None = None
    cgpa: float | None = None
    cgpa_display: str = "Not Available"
    branch: str | None = None
    year: str | None = None
    section: str | None = None
    group_name: str | None = None
    group_display: str | None = None
    is_registered: bool
    team_number: str | None = None
    is_team_leader: bool = False
    created_at: datetime


class StudentUploadRowError(BaseModel):
    row_number: int
    registration_number: str | None = None
    error: str


class StudentImportChangePreview(BaseModel):
    registration_number: str
    name: str
    action: Literal["INSERT", "UPDATE", "DELETE"]
    section: str | None = None
    branch: str | None = None
    year: str | None = None
    previous_cgpa: float | None = None
    new_cgpa: float | None = None
    previous_cgpa_display: str | None = None
    new_cgpa_display: str | None = None
    changed_fields: list[str] = []


class StudentUploadResponse(BaseModel):
    filename: str | None = None
    dry_run: bool = False
    total_rows: int
    imported_count: int
    updated_count: int
    skipped_count: int
    unchanged_count: int = 0
    duplicate_count: int = 0
    invalid_count: int = 0
    failed_count: int
    manual_verification_count: int = 0
    removed_count: int = 0
    group_a_count: int = 0
    group_b_count: int = 0
    errors: list[StudentUploadRowError]
    manual_verification_rows: list[StudentUploadRowError] = []
    preview_changes: list[StudentImportChangePreview] = []


class StudentDataFileInfo(BaseModel):
    found: bool
    filename: str | None = None
    relative_path: str | None = None
    size_bytes: int | None = None
    modified_at: datetime | None = None
    file_hash: str | None = None
    is_new_or_modified: bool = False


class StudentImportLogItem(BaseModel):
    id: int
    admin_username: str
    filename: str
    file_hash: str | None = None
    source_type: str
    status: str
    total_rows: int
    inserted_count: int
    updated_count: int
    unchanged_count: int
    invalid_count: int
    duplicate_count: int
    manual_verification_count: int
    created_at: datetime


class StudentDataManagementOverview(BaseModel):
    data_directory: str
    total_students_in_db: int
    students_with_cgpa: int
    students_without_cgpa: int
    latest_data_file: StudentDataFileInfo
    last_import: StudentImportLogItem | None = None
    recent_logs: list[StudentImportLogItem] = []


class AdminDashboardStats(BaseModel):
    total_students: int
    total_teams: int
    two_member_teams: int
    three_member_teams: int
    four_member_teams: int
    students_not_registered: int
    total_registered_students: int
    portal_status: str = "RUNNING"
    team_selection_status: str = "RUNNING"
    faculty_selection_status: str = "RUNNING"
    email_sent_count: int = 0
    email_failed_count: int = 0
    email_pending_count: int = 0
    total_faculty: int = 0
    active_faculty: int = 0
    faculty_with_allocated_teams: int = 0
    total_allocated_teams: int = 0
    unallocated_teams: int = 0
    total_students_under_faculty: int = 0
    iii_ii_students: int = 0
    ii_ii_students: int = 0


class BatchStudentImportRejectedRow(BaseModel):
    source: Literal["NOMINAL", "DOB", "JOIN"]
    row_number: int | None = None
    registration_number: str | None = None
    student_name: str | None = None
    reason: str


class BatchStudentImportResponse(BaseModel):
    batch: Literal["III-II CSE", "II-II CSE"]
    dry_run: bool = True
    nominal_filename: str | None = None
    dob_filename: str | None = None
    total_nominal_rows: int = 0
    total_dob_rows: int = 0
    matched_count: int = 0
    rejected_count: int = 0
    unmatched_nominal_count: int = 0
    unmatched_dob_count: int = 0
    duplicate_count: int = 0
    inserted_count: int = 0
    updated_count: int = 0
    unchanged_count: int = 0
    preview_changes: list[StudentImportChangePreview] = []
    rejected_rows: list[BatchStudentImportRejectedRow] = []


class TeamImportErrorRow(BaseModel):
    row_number: int | None = None
    team_number: str | None = None
    registration_number: str | None = None
    student_name: str | None = None
    error_type: Literal["VALIDATION", "DUPLICATE", "MISSING_STUDENT", "CONFLICT"]
    reason: str


class TeamImportPreviewItem(BaseModel):
    team_number: str
    group_name: str
    academic_year: str = "Unclassified"
    is_known_academic_year: bool = True
    academic_year_note: str | None = None
    team_size: int
    leader_registration_number: str
    leader_name: str
    member_registrations: list[str] = []
    faculty_name: str | None = None


class TeamImportResponse(BaseModel):
    filename: str
    dry_run: bool = True
    detected_columns: dict[str, str] = {}
    total_rows: int = 0
    total_teams_detected: int = 0
    valid_teams_count: int = 0
    imported_teams_count: int = 0
    imported_members_count: int = 0
    skipped_count: int = 0
    failed_count: int = 0
    duplicate_count: int = 0
    conflict_count: int = 0
    preview_teams: list[TeamImportPreviewItem] = []
    errors: list[TeamImportErrorRow] = []


class PortalAvailabilityResponse(BaseModel):
    portal_status: str
    available: bool
    message: str | None = None
    team_selection_status: str = "RUNNING"
    faculty_selection_status: str = "RUNNING"
    faculty_selection_available: bool = True
    faculty_selection_message: str | None = None


class ServerAuditLogItem(BaseModel):
    id: int
    admin_username: str
    action: str
    status: str
    deployment_id: str | None = None
    service_id: str | None = None
    details: str | None = None
    created_at: datetime


class ServerStatusResponse(BaseModel):
    status: str
    portal_status: str
    team_selection_status: str = "RUNNING"
    faculty_selection_status: str = "RUNNING"
    health_status: str
    configured: bool
    can_start: bool = True
    can_stop: bool
    faculty_can_start: bool = True
    faculty_can_stop: bool = True
    can_start_independently: bool
    provider: str = "Application Controller"
    environment_configured: bool
    service_configured: bool
    controller_configured: bool
    database_protected: bool
    last_started_at: datetime | None = None
    last_stopped_at: datetime | None = None
    faculty_last_started_at: datetime | None = None
    faculty_last_stopped_at: datetime | None = None
    updated_at: datetime | None = None
    updated_by: str | None = None
    active_deployment_id: str | None = None
    active_deployment_status: str | None = None
    message: str
    faculty_message: str = ""
    limitation_notice: str | None = None
    audit_logs: list[ServerAuditLogItem] = []


class ServerActionResponse(BaseModel):
    ok: bool
    action: str
    status: str
    message: str
    server_target: str = "team_selection"
    team_selection_status: str | None = None
    faculty_selection_status: str | None = None
    deployment_id: str | None = None
    timestamp: datetime


class FacultySubjectItem(BaseModel):
    id: int | None = None
    subject_order: int
    subject_name: str
    year: str | None = None
    semester: str | None = None
    section: str | None = None


class FacultySummaryItem(BaseModel):
    id: int
    faculty_code: str
    original_serial_number: int
    name: str
    department: str
    designation: str | None = None
    subjects_assigned: str | None = None
    year: str | None = None
    semester: str | None = None
    section: str | None = None
    admin_responsibilities: str | None = None
    email: str | None = None
    mobile: str | None = None
    status: Literal["Active", "Inactive"]
    two_p_teams: int = 0
    three_p_teams: int = 0
    four_p_teams: int = 0
    total_teams: int = 0
    total_students: int = 0
    all_years_teams: int = 0
    second_year_teams: int = 0
    third_year_teams: int = 0
    max_teams: int = 4
    allocated_teams: int = 0
    remaining_slots: int = 4
    ii_year_capacity: int | None = None
    iii_year_capacity: int | None = None
    ii_year_assigned_students: int = 0
    iii_year_assigned_students: int = 0
    is_eligible_for_selection: bool = True
    is_available: bool = True
    availability_status: str = "AVAILABLE"
    assisting_faculty_note: str | None = None
    expected_student_count: int = 0
    actual_student_count: int = 0
    student_count_difference: int = 0
    pending_teams_count: int = 0
    approved_teams_count: int = 0
    rejected_teams_count: int = 0
    final_accepted: bool = False
    final_accepted_at: datetime | None = None
    ii_year_final_accepted: bool = False
    ii_year_final_accepted_at: datetime | None = None
    iii_year_final_accepted: bool = False
    iii_year_final_accepted_at: datetime | None = None
    ii_year_pending_teams: int = 0
    ii_year_approved_teams: int = 0
    ii_year_rejected_teams: int = 0
    iii_year_pending_teams: int = 0
    iii_year_approved_teams: int = 0
    iii_year_rejected_teams: int = 0
    subjects: list[FacultySubjectItem] = []
    created_at: datetime
    updated_at: datetime


class FacultyAllocatedTeamItem(BaseModel):
    allocation_id: int
    team_id: int
    team_number: str
    team_size: int
    group_name: str
    academic_year: str = "Unclassified"
    is_known_academic_year: bool = True
    academic_year_note: str | None = None
    leader_name: str
    leader_registration_number: str
    is_locked: bool
    approval_status: str = "PENDING"
    approved_at: datetime | None = None
    rejected_at: datetime | None = None
    rejection_reason: str | None = None
    is_final_accepted: bool = False
    final_accepted_at: datetime | None = None
    allocated_by: str
    allocated_at: datetime
    submitted_at: datetime
    meeting_confirmed_by_student: bool = False
    meeting_confirmed_at: datetime | None = None
    faculty_meeting_status: str = "AWAITING_VERIFICATION"
    faculty_meeting_remarks: str | None = None
    faculty_meeting_date: date | None = None
    next_meeting_date: date | None = None
    faculty_meeting_verified_at: datetime | None = None
    project_title: "ProjectTitleSummary | None" = None
    members: list[TeamMemberResponse] = []


class FacultyMeetingVerifyRequest(BaseModel):
    status: str = Field(..., pattern="^(COMPLETED|NOT_COMPLETED)$")
    remarks: str | None = Field(default=None, max_length=1500)
    meeting_date: date | None = None
    next_meeting_date: date | None = None


class FacultyMeetingVerifyResponse(BaseModel):
    ok: bool = True
    message: str
    team_id: int
    faculty_meeting_status: str
    faculty_meeting_date: date | None = None
    next_meeting_date: date | None = None
    faculty_meeting_remarks: str | None = None
    faculty_meeting_verified_at: datetime | None = None


class FacultyDetailResponse(FacultySummaryItem):
    assigned_teams: list[FacultyAllocatedTeamItem] = []


class FacultyCreateRequest(BaseModel):
    original_serial_number: int | None = Field(default=None, ge=1, le=9999)
    faculty_code: str | None = Field(default=None, max_length=20)
    name: str = Field(..., min_length=2, max_length=150)
    department: str = Field(default="CSE", min_length=2, max_length=80)
    designation: str | None = Field(default=None, max_length=120)
    subjects_assigned: str | None = Field(default=None, max_length=1000)
    year: str | None = Field(default=None, max_length=40)
    semester: str | None = Field(default=None, max_length=40)
    section: str | None = Field(default=None, max_length=80)
    admin_responsibilities: str | None = Field(default=None, max_length=1000)
    email: EmailStr | None = None
    mobile: str | None = Field(default=None, max_length=20)
    status: Literal["Active", "Inactive"] = "Active"
    max_teams: int = Field(default=4, ge=0, le=50)
    subjects: list[FacultySubjectItem] = []

    @field_validator("faculty_code")
    @classmethod
    def clean_faculty_code(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = re.sub(r"\s+", "", v.strip()).upper()
        if not cleaned:
            return None
        if not re.match(r"^[A-Z0-9][A-Z0-9_-]{1,19}$", cleaned):
            raise ValueError(
                "Faculty ID must be 2-20 characters using letters, numbers, '-' or '_'."
            )
        return cleaned

    @field_validator("name")
    @classmethod
    def clean_faculty_name(cls, v: str) -> str:
        cleaned = normalize_name(v)
        if not cleaned:
            raise ValueError("Faculty name is required.")
        if len(cleaned) < 2 or not re.match(r"^[A-Za-z][A-Za-z .',()&-]{1,149}$", cleaned):
            raise ValueError(
                "Enter a valid faculty name (starts with a letter, at least 2 characters)."
            )
        return cleaned

    @field_validator("department")
    @classmethod
    def clean_department(cls, v: str) -> str:
        cleaned = normalize_name(v)
        return cleaned or "CSE"

    @field_validator("email")
    @classmethod
    def clean_faculty_email(cls, v: EmailStr | None) -> str | None:
        if v is None:
            return None
        cleaned = normalize_email(str(v))
        if cleaned and not is_valid_email(cleaned):
            raise ValueError("Enter a valid email address.")
        return cleaned or None

    @field_validator("mobile")
    @classmethod
    def clean_faculty_mobile(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        cleaned = normalize_mobile(v)
        if not MOBILE_REGEX.match(cleaned):
            raise ValueError("Enter a valid 10-digit Indian mobile number starting with 6-9.")
        return cleaned


class FacultyUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=150)
    department: str | None = Field(default=None, min_length=2, max_length=80)
    designation: str | None = Field(default=None, max_length=120)
    subjects_assigned: str | None = Field(default=None, max_length=1000)
    year: str | None = Field(default=None, max_length=40)
    semester: str | None = Field(default=None, max_length=40)
    section: str | None = Field(default=None, max_length=80)
    admin_responsibilities: str | None = Field(default=None, max_length=1000)
    email: EmailStr | None = None
    mobile: str | None = Field(default=None, max_length=20)
    status: Literal["Active", "Inactive"] | None = None
    subjects: list[FacultySubjectItem] | None = None
    two_p_teams: int | None = Field(default=None, ge=0, le=999)
    three_p_teams: int | None = Field(default=None, ge=0, le=999)
    four_p_teams: int | None = Field(default=None, ge=0, le=999)
    max_teams: int | None = Field(default=None, ge=0, le=50)

    @field_validator("name")
    @classmethod
    def clean_opt_faculty_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = normalize_name(v)
        if not cleaned:
            raise ValueError("Faculty name cannot be empty.")
        if len(cleaned) < 2 or not re.match(r"^[A-Za-z][A-Za-z .',()&-]{1,149}$", cleaned):
            raise ValueError(
                "Enter a valid faculty name (starts with a letter, at least 2 characters)."
            )
        return cleaned

    @field_validator("department")
    @classmethod
    def clean_opt_department(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return normalize_name(v) or None

    @field_validator("email")
    @classmethod
    def clean_opt_email(cls, v: EmailStr | None) -> str | None:
        if v is None:
            return None
        cleaned = normalize_email(str(v))
        if cleaned and not is_valid_email(cleaned):
            raise ValueError("Enter a valid email address.")
        return cleaned or None

    @field_validator("mobile")
    @classmethod
    def clean_opt_mobile(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        cleaned = normalize_mobile(v)
        if not MOBILE_REGEX.match(cleaned):
            raise ValueError("Enter a valid 10-digit Indian mobile number starting with 6-9.")
        return cleaned


class FacultyTeamCountsUpdateRequest(BaseModel):
    two_p_teams: int = Field(..., ge=0, le=999)
    three_p_teams: int = Field(..., ge=0, le=999)
    four_p_teams: int = Field(..., ge=0, le=999)
    max_teams: int | None = Field(default=None, ge=0, le=50)


class FacultyTeamAssignRequest(BaseModel):
    faculty_id: int = Field(..., ge=1)
    team_id: int = Field(..., ge=1)
    reason: str | None = Field(default=None, max_length=500)


class FacultyTeamReassignRequest(BaseModel):
    new_faculty_id: int = Field(..., ge=1)
    reason: str | None = Field(default=None, max_length=500)


class AllocationHistoryItem(BaseModel):
    id: int
    team_id: int | None = None
    team_number: str
    previous_faculty_id: int | None = None
    previous_faculty_name: str | None = None
    new_faculty_id: int | None = None
    new_faculty_name: str | None = None
    action: str
    reason: str | None = None
    changed_by: str
    changed_at: datetime


class FacultyImportResponse(BaseModel):
    total_rows_read: int
    imported_count: int
    updated_count: int
    skipped_count: int
    missing_serial_numbers: list[int] = []
    errors: list[str] = []


class FacultyDashboardOverview(BaseModel):
    total_faculty: int
    active_faculty: int
    inactive_faculty: int
    assigned_faculty: int = 0
    total_registered_teams: int = 0
    total_allocated_teams: int
    unallocated_teams: int
    total_two_p_teams: int
    total_three_p_teams: int
    total_four_p_teams: int
    total_students_under_faculty: int
    faculty_without_teams: list[FacultySummaryItem] = []
    faculty_workload: list[FacultySummaryItem] = []
    missing_serial_numbers: list[int] = []


class FacultyGuideOptionItem(BaseModel):
    id: int
    faculty_code: str
    original_serial_number: int
    name: str
    department: str
    designation: str | None = None
    academic_year: str = "III Year"
    total_capacity: int = 0
    assigned_students: int = 0
    max_teams: int
    allocated_teams: int
    remaining_slots: int
    can_accommodate: bool = True
    is_full: bool


class FacultySlotsImportResponse(BaseModel):
    total_rows_read: int
    eligible_count: int
    no_slots_count: int
    imported_count: int
    updated_count: int
    unchanged_count: int
    ii_year_total_capacity: int
    iii_year_total_capacity: int
    excluded_no_slots_names: list[str] = []


class FacultySelectionHistoryItem(BaseModel):
    id: int
    faculty_id: int
    faculty_name: str
    faculty_department: str | None = None
    faculty_designation: str | None = None
    selected_by_reg: str
    meeting_confirmed: bool = False
    meeting_confirmed_at: datetime | None = None
    approval_status: str = "PENDING"
    rejection_reason: str | None = None
    decided_at: datetime | None = None
    created_at: datetime


class FacultyGuideSelectionInfo(BaseModel):
    team_number: str
    team_size: int
    academic_year: str = "III Year"
    faculty_id: int
    faculty_name: str
    faculty_department: str
    faculty_designation: str | None = None
    allocated_at: datetime
    approval_status: str = "PENDING"
    rejection_reason: str | None = None
    approved_at: datetime | None = None
    rejected_at: datetime | None = None
    meeting_confirmed: bool = False
    meeting_confirmed_at: datetime | None = None
    faculty_meeting_status: str = "AWAITING_VERIFICATION"
    faculty_meeting_date: date | None = None
    next_meeting_date: date | None = None
    faculty_meeting_remarks: str | None = None
    members: list[TeamMemberResponse] = []


class StudentFacultyGuideStatusResponse(BaseModel):
    server_available: bool
    already_selected: bool
    can_choose_another_faculty: bool = False
    academic_year: str = "III Year"
    message: str | None = None
    team: TeamResponse
    selection: FacultyGuideSelectionInfo | None = None
    selection_history: list[FacultySelectionHistoryItem] = []
    faculties: list[FacultyGuideOptionItem] = []


class StudentFacultyGuideSelectRequest(BaseModel):
    faculty_id: int = Field(..., ge=1)
    meeting_confirmed: bool = False


class StudentFacultyGuideSelectResponse(BaseModel):
    ok: bool = True
    message: str
    selection: FacultyGuideSelectionInfo


_FACULTY_EMAIL_RE = re.compile(r"^[a-z0-9._%+-]+@rgmcet\.edu\.in$")


def _validate_rgmcet_email(value: str) -> str:
    cleaned = (value or "").strip().lower()
    if not _FACULTY_EMAIL_RE.match(cleaned):
        raise ValueError("Faculty email must be a valid @rgmcet.edu.in address.")
    return cleaned


class FacultyAccountCreateRequest(BaseModel):
    faculty_id: int | None = Field(default=None, ge=1)
    faculty_name: str | None = Field(default=None, min_length=2, max_length=150)
    email: str | None = Field(default=None, max_length=255)
    designation: str | None = Field(default=None, max_length=120)
    initial_password: str | None = Field(default=None, min_length=6, max_length=128)

    @model_validator(mode="after")
    def validate_source(self):
        if self.faculty_id is None and not (self.faculty_name and self.faculty_name.strip()):
            raise ValueError("Provide either faculty_id or faculty_name.")
        if self.faculty_name:
            self.faculty_name = normalize_name(self.faculty_name)
        if self.email is not None and self.email.strip():
            self.email = _validate_rgmcet_email(self.email)
        else:
            self.email = None
        if self.designation is not None:
            self.designation = self.designation.strip() or None
        if self.initial_password is not None and not self.initial_password.strip():
            self.initial_password = None
        return self


class FacultyAccountEmailUpdateRequest(BaseModel):
    email: str = Field(..., max_length=255)

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return _validate_rgmcet_email(v)


class FacultyAccountPasswordUpdateRequest(BaseModel):
    new_password: str | None = Field(default=None, min_length=6, max_length=128)

    @field_validator("new_password")
    @classmethod
    def clean_password(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class FacultyAccountItem(BaseModel):
    id: int
    faculty_id: int | None = None
    faculty_code: str | None = None
    faculty_name: str
    designation: str | None = None
    username: str
    role: str
    is_active: bool
    must_change_password: bool
    created_at: datetime
    updated_at: datetime


class FacultyAccountResetResponse(BaseModel):
    ok: bool = True
    message: str
    account: FacultyAccountItem


class FacultyAccountProvisionAllResponse(BaseModel):
    ok: bool = True
    created_count: int
    skipped_count: int
    accounts: list[FacultyAccountItem] = []


class TeamEvaluationItem(BaseModel):
    team_id: int
    assignment_status: Literal[
        "NOT_SUBMITTED", "SUBMITTED", "UNDER_REVIEW", "NEEDS_REVISION", "APPROVED"
    ] = "SUBMITTED"
    project_title: str | None = None
    submission_url: str | None = None
    evaluation_marks: float | None = None
    evaluation_remarks: str | None = None
    evaluated_by: str | None = None
    evaluated_at: datetime | None = None


class TeamEvaluationUpdateRequest(BaseModel):
    assignment_status: Literal[
        "NOT_SUBMITTED", "SUBMITTED", "UNDER_REVIEW", "NEEDS_REVISION", "APPROVED"
    ]
    project_title: str | None = Field(default=None, max_length=200)
    submission_url: str | None = Field(default=None, max_length=500)
    evaluation_marks: float | None = Field(default=None, ge=0, le=100)
    evaluation_remarks: str | None = Field(default=None, max_length=2000)


class TeamRejectRequest(BaseModel):
    rejection_reason: str = Field(..., min_length=3, max_length=1000)

    @field_validator("rejection_reason")
    @classmethod
    def clean_reason(cls, v: str) -> str:
        cleaned = " ".join(v.strip().split())
        if len(cleaned) < 3:
            raise ValueError("Rejection reason must be at least 3 characters.")
        return cleaned


class TeamApprovalDecisionResponse(BaseModel):
    ok: bool = True
    message: str
    team_id: int
    team_number: str
    approval_status: str
    approved_at: datetime | None = None
    rejected_at: datetime | None = None
    rejection_reason: str | None = None


class FacultyClearAssignedTeamsRequest(BaseModel):
    confirm_text: str = Field(..., min_length=3, max_length=40)
    reason: str | None = Field(default=None, max_length=500)


class FacultyClearAssignedTeamsResponse(BaseModel):
    ok: bool = True
    cleared_count: int
    affected_team_numbers: list[str] = []
    message: str


class WeeklyActivityCreateRequest(BaseModel):
    team_id: int | None = Field(default=None, ge=1)
    team_ids: list[int] | None = None
    week_number: int = Field(..., ge=1, le=52)
    title: str = Field(..., min_length=3, max_length=250)
    description: str = Field(..., min_length=5, max_length=2000)
    expected_work: str = Field(..., min_length=3, max_length=2000)
    requirements: str | None = Field(default=None, max_length=2000)
    reference_links: str | None = Field(default=None, max_length=1500)
    instructions: str | None = Field(default=None, max_length=2000)
    start_date: date
    due_date: date

    @field_validator("title", "description", "expected_work")
    @classmethod
    def clean_text(cls, v: str) -> str:
        cleaned = " ".join((v or "").strip().split())
        if len(cleaned) < 3:
            raise ValueError("Field must not be empty.")
        return cleaned

    @model_validator(mode="after")
    def validate_dates_and_teams(self):
        if self.due_date < self.start_date:
            raise ValueError("Due date must be on or after start date.")
        if self.team_id is None and not self.team_ids:
            raise ValueError("Provide team_id or team_ids.")
        return self


class WeeklyActivityUpdateRequest(BaseModel):
    week_number: int | None = Field(default=None, ge=1, le=52)
    title: str | None = Field(default=None, min_length=3, max_length=250)
    description: str | None = Field(default=None, min_length=5, max_length=2000)
    expected_work: str | None = Field(default=None, min_length=3, max_length=2000)
    requirements: str | None = Field(default=None, max_length=2000)
    reference_links: str | None = Field(default=None, max_length=1500)
    instructions: str | None = Field(default=None, max_length=2000)
    start_date: date | None = None
    due_date: date | None = None


class WeeklyProgressUpdateRequest(BaseModel):
    status: str = Field(...)
    work_summary: str | None = Field(default=None, max_length=2000)
    work_completed: str | None = Field(default=None, max_length=2000)
    challenges_faced: str | None = Field(default=None, max_length=2000)
    github_url: str | None = Field(default=None, max_length=500)
    deployment_url: str | None = Field(default=None, max_length=500)

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str) -> str:
        cleaned = (v or "").strip().upper()
        if cleaned not in (
            "NOT_STARTED",
            "IN_PROGRESS",
            "SUBMITTED",
            "UNDER_REVIEW",
            "COMPLETED",
            "REVISION_REQUIRED",
        ):
            raise ValueError("Invalid weekly progress status.")
        return cleaned

    @field_validator("work_summary", "work_completed", "challenges_faced", "github_url", "deployment_url")
    @classmethod
    def clean_summary(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = " ".join(v.strip().split())
        return cleaned or None


class WeeklyActivityAttachmentItem(BaseModel):
    id: int
    attachment_kind: str
    file_name: str
    content_type: str
    file_size_bytes: int
    uploaded_by: str
    uploaded_at: datetime


class WeeklyProgressEntryItem(BaseModel):
    id: int
    status: str
    work_summary: str | None = None
    work_completed: str | None = None
    challenges_faced: str | None = None
    github_url: str | None = None
    deployment_url: str | None = None
    faculty_remarks: str | None = None
    reviewed_at: datetime | None = None
    submitted_by: str
    submitted_at: datetime
    attachments: list[WeeklyActivityAttachmentItem] = []


class WeeklyActivityItem(BaseModel):
    id: int
    faculty_id: int
    faculty_name: str | None = None
    team_id: int
    team_number: str
    academic_year: str
    week_number: int
    title: str
    description: str
    expected_work: str
    requirements: str | None = None
    reference_links: str | None = None
    instructions: str | None = None
    is_locked: bool = False
    review_status: str | None = None
    faculty_remarks: str | None = None
    reviewed_at: datetime | None = None
    start_date: date
    due_date: date
    current_status: str = "NOT_STARTED"
    work_summary: str | None = None
    work_completed: str | None = None
    challenges_faced: str | None = None
    github_url: str | None = None
    deployment_url: str | None = None
    submitted_by: str | None = None
    submitted_at: datetime | None = None
    is_overdue: bool = False
    due_soon: bool = False
    created_at: datetime
    updated_at: datetime
    attachments: list[WeeklyActivityAttachmentItem] = []
    progress_history: list[WeeklyProgressEntryItem] = []


class FacultyWeeklyActivitiesResponse(BaseModel):
    total_activities: int
    completed_count: int
    in_progress_count: int
    not_started_count: int
    submitted_count: int = 0
    revision_required_count: int = 0
    overdue_count: int
    activities: list[WeeklyActivityItem] = []


class WeeklyActivityReviewRequest(BaseModel):
    decision: Literal["APPROVE", "REQUEST_REVISION", "COMPLETE"]
    faculty_remarks: str | None = Field(default=None, max_length=2000)
    lock_submission: bool = False


class AdminWeeklyActivityMonitoringResponse(BaseModel):
    total_activities_assigned: int = 0
    total_submissions: int = 0
    completed_activities: int = 0
    pending_activities: int = 0
    overdue_activities: int = 0
    revision_required_activities: int = 0
    completion_percentage: float = 0.0
    activities: list[WeeklyActivityItem] = []


class FacultyVisitItem(BaseModel):
    id: int
    faculty_id: int
    faculty_name: str | None = None
    team_id: int
    team_number: str
    academic_year: str
    file_name: str
    content_type: str
    file_size_bytes: int
    device_latitude: float | None = None
    device_longitude: float | None = None
    gps_status: str
    exif_latitude: float | None = None
    exif_longitude: float | None = None
    exif_captured_at: str | None = None
    remarks: str | None = None
    uploaded_at: datetime


class VisitTrendBucket(BaseModel):
    period: str
    visit_count: int


class FacultyVisitsResponse(BaseModel):
    total_assigned_teams: int
    teams_with_visits: int
    teams_without_visits: int
    total_visit_records: int
    last_recorded_visit_at: datetime | None = None
    weekly_trends: list[VisitTrendBucket] = []
    monthly_trends: list[VisitTrendBucket] = []
    visits: list[FacultyVisitItem] = []


class AdminFacultyApprovalSummary(BaseModel):
    faculty_id: int
    faculty_name: str
    faculty_code: str
    pending_count: int = 0
    approved_count: int = 0
    rejected_count: int = 0
    total_assigned: int = 0


class AdminTeamApprovalsResponse(BaseModel):
    total_teams: int
    pending_count: int
    approved_count: int
    rejected_count: int
    faculty_summary: list[AdminFacultyApprovalSummary] = []
    teams: list[TeamResponse] = []


class ProjectTitleSubmitRequest(BaseModel):
    title: str = Field(..., min_length=5, max_length=300)
    description: str | None = Field(default=None, max_length=1500)

    @field_validator("title")
    @classmethod
    def clean_title(cls, v: str) -> str:
        cleaned = " ".join((v or "").strip().split())
        if len(cleaned) < 5:
            raise ValueError("Project title must be at least 5 characters long.")
        return cleaned

    @field_validator("description")
    @classmethod
    def clean_desc(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = " ".join(v.strip().split())
        return cleaned or None


class ProjectTitleRejectRequest(BaseModel):
    rejection_reason: str = Field(..., min_length=5, max_length=1000)
    faculty_suggestions: str = Field(..., min_length=5, max_length=1500)

    @field_validator("rejection_reason", "faculty_suggestions")
    @classmethod
    def clean_feedback(cls, v: str) -> str:
        cleaned = " ".join((v or "").strip().split())
        if len(cleaned) < 5:
            raise ValueError("Provide at least 5 characters.")
        return cleaned


class ProjectTitleSubmissionItem(BaseModel):
    id: int
    version: int
    title: str
    description: str | None = None
    status: str
    submitted_by: str
    submitted_at: datetime
    reviewed_by_faculty_id: int | None = None
    reviewed_by_faculty_name: str | None = None
    reviewed_at: datetime | None = None
    rejection_reason: str | None = None
    faculty_suggestions: str | None = None
    updated_at: datetime


class ProjectTitleSummary(BaseModel):
    status: str = "NOT_SUBMITTED"
    current_title: str | None = None
    description: str | None = None
    submitted_by: str | None = None
    submitted_at: datetime | None = None
    updated_at: datetime | None = None
    reviewed_at: datetime | None = None
    reviewed_by_faculty_id: int | None = None
    reviewed_by_faculty_name: str | None = None
    rejection_reason: str | None = None
    faculty_suggestions: str | None = None
    version: int = 0
    history: list[ProjectTitleSubmissionItem] = []


class YearCountValidationSummary(BaseModel):
    academic_year: str
    batch_label: str
    expected_student_count: int = 0
    actual_student_count: int = 0
    pending_student_count: int = 0
    remaining_student_capacity: int = 0
    is_selection_open: bool = True
    difference: int = 0
    is_matched: bool = False
    total_teams: int = 0
    pending_teams: int = 0
    approved_teams: int = 0
    rejected_teams: int = 0
    final_accepted_teams: int = 0
    already_final_accepted: bool = False
    final_accepted_at: datetime | None = None
    duplicate_registration_numbers: list[str] = []
    inconsistent_team_numbers: list[str] = []
    can_final_accept: bool = False
    blocking_reason: str | None = None


class FacultyCountValidationSummary(BaseModel):
    expected_student_count: int = 0
    actual_student_count: int = 0
    assigned_student_count: int = 0
    difference: int = 0
    expected_ii_year_students: int = 0
    actual_ii_year_students: int = 0
    ii_year_difference: int = 0
    expected_iii_year_students: int = 0
    actual_iii_year_students: int = 0
    iii_year_difference: int = 0
    is_matched: bool = False
    total_teams: int = 0
    pending_teams: int = 0
    approved_teams: int = 0
    rejected_teams: int = 0
    final_accepted_teams: int = 0
    already_final_accepted: bool = False
    final_accepted_at: datetime | None = None
    duplicate_registration_numbers: list[str] = []
    inconsistent_team_numbers: list[str] = []
    can_final_accept: bool = False
    blocking_reason: str | None = None
    second_year: YearCountValidationSummary | None = None
    third_year: YearCountValidationSummary | None = None


class FacultyStudentAllocationUpdateRequest(BaseModel):
    ii_year_capacity: int = Field(..., ge=0, le=500)
    iii_year_capacity: int = Field(..., ge=0, le=500)


class AdminYearAllocationSummary(BaseModel):
    second_year_total_students: int = 0
    third_year_total_students: int = 0
    total_available_students: int = 0
    second_year_allocated: int = 0
    third_year_allocated: int = 0
    total_allocated: int = 0
    second_year_unallocated: int = 0
    third_year_unallocated: int = 0
    total_unallocated: int = 0
    allocation_status: Literal["FULLY_ALLOCATED", "PARTIALLY_ALLOCATED", "ALLOCATION_MISMATCH"] = "PARTIALLY_ALLOCATED"
    faculties: list[FacultySummaryItem] = []


class FacultyFinalAcceptanceResponse(BaseModel):
    ok: bool = True
    message: str
    academic_year: str | None = None
    final_accepted_teams_count: int
    expected_student_count: int
    actual_student_count: int
    final_accepted_at: datetime
    eligible_student_recipients: int = 0
    faculty_recipients: int = 0
    emails_queued: int = 0


class FacultyPortalDashboardResponse(BaseModel):
    account: FacultyAccountItem
    faculty_selection_status: str = "RUNNING"
    faculty_profile: FacultySummaryItem | None = None
    allocated_teams: list[FacultyAllocatedTeamItem] = []
    evaluations: dict[int, TeamEvaluationItem] = {}
    count_validation: FacultyCountValidationSummary | None = None


class AdminRecentVisitItem(BaseModel):
    id: int
    team_id: int
    team_number: str
    academic_year: str
    faculty_name: str
    uploaded_at: datetime
    gps_status: str
    device_latitude: float | None = None
    device_longitude: float | None = None
    remarks: str | None = None


class AdminMonitoringOverviewResponse(BaseModel):
    second_year_teams: int = 0
    third_year_teams: int = 0
    unclassified_teams: int = 0
    titles_not_submitted: int = 0
    titles_pending: int = 0
    titles_approved: int = 0
    titles_rejected: int = 0
    total_weekly_activities: int = 0
    activities_completed: int = 0
    activities_in_progress: int = 0
    activities_not_started: int = 0
    activities_overdue: int = 0
    total_visit_records: int = 0
    teams_with_visits: int = 0
    teams_without_visits: int = 0
    recent_visits: list[AdminRecentVisitItem] = []


class AdminFacultyAnalyticsRow(BaseModel):
    faculty_id: int
    faculty_name: str
    department: str
    total_assigned_teams: int = 0
    pending_teams: int = 0
    approved_teams: int = 0
    rejected_teams: int = 0
    approval_percentage: float = 0.0
    is_available: bool = True
    availability_status: str = "AVAILABLE"


class AdminProjectStatusBucket(BaseModel):
    status_key: str
    label: str
    count: int = 0
    percentage: float = 0.0


class AdminFacultyMonitoringAnalyticsResponse(BaseModel):
    # Meeting analytics
    total_allocated_teams: int = 0
    teams_confirmed_meeting: int = 0
    teams_not_meeting: int = 0
    meetings_verified_completed: int = 0
    meetings_verified_not_completed: int = 0
    meetings_awaiting_verification: int = 0
    meeting_confirmation_percentage: float = 0.0
    not_meeting_percentage: float = 0.0
    # Faculty approval analytics
    total_faculty_allocations: int = 0
    pending_approvals: int = 0
    approved_teams: int = 0
    rejected_teams: int = 0
    teams_waiting_new_faculty: int = 0
    faculty_rows: list[AdminFacultyAnalyticsRow] = []
    # Project status analytics
    total_projects: int = 0
    projects_in_progress: int = 0
    projects_pending_review: int = 0
    projects_approved: int = 0
    projects_rejected: int = 0
    completed_projects: int = 0
    project_status_distribution: list[AdminProjectStatusBucket] = []
    # Filter options
    faculty_names: list[str] = []
    departments: list[str] = []


class ProjectReviewCreateRequest(BaseModel):
    review_stage: str = Field(..., pattern="^(Review 1|Review 2|Review 3|Final Review)$")
    review_date: date
    review_status: str = Field(
        default="COMPLETED",
        pattern="^(PENDING|IN_PROGRESS|APPROVED|NEEDS_REVISION|COMPLETED)$",
    )
    faculty_remarks: str = Field(..., min_length=3, max_length=2000)
    progress_percentage: int = Field(..., ge=0, le=100)
    next_review_date: date | None = None

    @field_validator("faculty_remarks")
    @classmethod
    def clean_remarks(cls, v: str) -> str:
        cleaned = " ".join((v or "").strip().split())
        if len(cleaned) < 3:
            raise ValueError("Faculty remarks must be at least 3 characters.")
        return cleaned


class ProjectReviewItem(BaseModel):
    id: int
    team_id: int
    team_number: str
    faculty_id: int
    faculty_name: str
    project_title: str
    review_stage: str
    review_number: int
    review_date: date
    review_status: str
    faculty_remarks: str
    progress_percentage: int
    next_review_date: date | None = None
    created_at: datetime


class TeamReviewsSummaryResponse(BaseModel):
    latest_progress_percentage: int = 0
    total_reviews: int = 0
    reviews: list[ProjectReviewItem] = []
