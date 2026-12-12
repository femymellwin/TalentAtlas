from datetime import date, datetime
from typing import Literal
import re
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Role = Literal["admin", "recruiter", "viewer"]
Status = Literal["new", "contacted", "screening", "shortlisted", "interview", "offer", "hired", "on_hold", "not_interested", "active", "submitted", "joined", "offered", "rejected"]
Stage = Literal["submitted", "screening", "shortlisted", "interview", "offer", "hired", "rejected", "withdrawn"]

class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

def normalize_email(value):
    if value is None or not str(value).strip():
        return None
    value = str(value).strip().lower()
    if len(value) > 254 or not re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+", value):
        raise ValueError("Enter a valid email address.")
    return value

def normalize_phone(value):
    value = str(value or "").strip()
    if not value:
        return ""
    if not re.fullmatch(r"[+\d\s().-]{6,40}", value):
        raise ValueError("Phone numbers may contain digits, +, spaces, brackets and dashes.")
    digits = re.sub(r"\D", "", value)
    if not 6 <= len(digits) <= 18:
        raise ValueError("Enter a valid phone number with country code where possible.")
    return ("+" if value.startswith("+") else "") + digits

class CandidateIn(StrictModel):
    full_name: str = Field(min_length=2, max_length=160)
    email: str | None = None
    phone: str = ""
    headline: str = Field(default="", max_length=300)
    current_title: str = Field(default="", max_length=160)
    current_company: str = Field(default="", max_length=160)
    experience_years: float | None = Field(default=None, ge=0, le=70)
    country_code: str | None = Field(default=None, min_length=2, max_length=2)
    region_id: int | None = Field(default=None, gt=0)
    city_id: int | None = Field(default=None, gt=0)
    location_note: str = Field(default="", max_length=200)
    preferred_city_ids: list[int] = Field(default_factory=list, max_length=30)
    work_mode: Literal["flexible", "onsite", "hybrid", "remote"] = "flexible"
    willing_to_relocate: bool = False
    notice_days: int | None = Field(default=None, ge=0, le=730)
    available_from: date | None = None
    current_salary: float | None = Field(default=None, ge=0, le=1_000_000_000)
    expected_salary: float | None = Field(default=None, ge=0, le=1_000_000_000)
    currency: str = Field(default="INR", pattern=r"^[A-Z]{3}$")
    salary_period: Literal["annual", "monthly", "hourly"] = "annual"
    employment_type: Literal["permanent", "contract", "freelance", "internship", "part_time"] = "permanent"
    education: str = Field(default="", max_length=300)
    languages: str = Field(default="", max_length=300)
    linkedin_url: str = Field(default="", max_length=500)
    portfolio_url: str = Field(default="", max_length=500)
    summary: str = Field(default="", max_length=15000)
    skills: list[str] = Field(default_factory=list, max_length=80)
    status: Status = "new"
    source_id: int | None = Field(default=None, gt=0)
    source_detail: str = Field(default="", max_length=500)
    referred_by_name: str = Field(default="", max_length=160)
    referred_by_email: str = ""
    referred_by_phone: str = ""
    consent_status: Literal["unrecorded", "consented", "withdrawn", "other_basis"] = "unrecorded"
    retention_until: date | None = None
    owner_id: int | None = Field(default=None, gt=0)
    row_version: int | None = Field(default=None, ge=1)
    _email = field_validator("email", mode="before")(normalize_email)
    _phone = field_validator("phone", "referred_by_phone", mode="before")(normalize_phone)
    @field_validator("referred_by_email")
    @classmethod
    def referral_email(cls, v):
        return normalize_email(v) or ""
    @field_validator("skills")
    @classmethod
    def clean_skills(cls, values):
        if any(not v.strip() or len(v.strip()) > 100 for v in values):
            raise ValueError("Each skill must contain 1-100 characters.")
        return list(dict.fromkeys(v.strip() for v in values))
    @field_validator("linkedin_url", "portfolio_url")
    @classmethod
    def safe_url(cls, value):
        if value and not re.match(r"^https?://[^\s]+$", value, re.I):
            raise ValueError("Use a complete HTTP or HTTPS URL.")
        return value

class SearchFilters(StrictModel):
    q: str = Field(default="", max_length=500)
    skills: list[str] = Field(default_factory=list, max_length=40)
    skill_mode: Literal["all", "any"] = "all"
    headline: str = Field(default="", max_length=200)
    company: str = Field(default="", max_length=160)
    experience_min: float | None = Field(default=None, ge=0, le=70)
    experience_max: float | None = Field(default=None, ge=0, le=70)
    country_code: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")
    region_id: int | None = Field(default=None, gt=0)
    city_id: int | None = Field(default=None, gt=0)
    preferred_city_id: int | None = Field(default=None, gt=0)
    status: Status | None = None
    source_id: int | None = Field(default=None, gt=0)
    referral: str = Field(default="", max_length=200)
    notice_max: int | None = Field(default=None, ge=0, le=730)
    available_before: date | None = None
    work_mode: Literal["onsite", "hybrid", "remote", "flexible"] | None = None
    employment_type: Literal["permanent", "contract", "freelance", "internship", "part_time"] | None = None
    relocation: bool | None = None
    education: str = Field(default="", max_length=200)
    language: str = Field(default="", max_length=100)
    owner_id: int | None = Field(default=None, gt=0)
    pool_id: int | None = Field(default=None, gt=0)
    created_from: date | None = None
    created_to: date | None = None
    updated_from: date | None = None
    resume_uploaded_from: date | None = None
    resume_uploaded_to: date | None = None
    resume_updated_from: date | None = None
    document_type: Literal["resume", "cv", "portfolio", "cover_letter", "other"] | None = None
    file_type: Literal["pdf", "docx", "doc", "txt"] | None = None
    resume_versions_min: int | None = Field(default=None, ge=1, le=100)
    has_resume: bool | None = None
    freshness: Literal["fresh", "stale", "missing"] | None = None
    expected_salary_min: float | None = Field(default=None, ge=0)
    expected_salary_max: float | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    salary_period: Literal["annual", "monthly", "hourly"] | None = None
    consent_status: Literal["unrecorded", "consented", "withdrawn", "other_basis"] | None = None
    sort: Literal["updated", "created", "experience_asc", "experience_desc", "name", "relevance"] = "updated"
    page: int = Field(default=1, ge=1, le=100000)
    page_size: int = Field(default=20, ge=5, le=100)
    @model_validator(mode="after")
    def ordered_ranges(self):
        pairs = [(self.experience_min, self.experience_max), (self.expected_salary_min, self.expected_salary_max),
                 (self.created_from, self.created_to), (self.resume_uploaded_from, self.resume_uploaded_to)]
        if any(a is not None and b is not None and a > b for a, b in pairs):
            raise ValueError("A minimum/from value cannot exceed its maximum/to value.")
        if (self.expected_salary_min is not None or self.expected_salary_max is not None) and (not self.currency or not self.salary_period):
            raise ValueError("Salary filters require a currency and salary period; no exchange-rate assumptions are made.")
        if any(not s.strip() or len(s) > 100 for s in self.skills):
            raise ValueError("Skills must contain 1-100 characters.")
        return self

class LoginIn(StrictModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)
    otp: str = Field(default="", max_length=8)
    csrf: str = Field(max_length=100)

class UserIn(StrictModel):
    full_name: str = Field(min_length=2, max_length=160)
    email: str
    role: Role = "recruiter"
    _email = field_validator("email", mode="before")(normalize_email)

class UserUpdate(StrictModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    role: Role | None = None
    active: bool | None = None

class PasswordChange(StrictModel):
    current_password: str = Field(max_length=128)
    new_password: str = Field(min_length=15, max_length=128)

class NoteIn(StrictModel):
    body: str = Field(min_length=1, max_length=10000)
    kind: Literal["general", "call", "screening", "interview", "email"] = "general"

class ReminderIn(StrictModel):
    candidate_id: int = Field(gt=0)
    title: str = Field(min_length=1, max_length=300)
    due_at: datetime
    assigned_to_id: int | None = Field(default=None, gt=0)
    @field_validator("due_at")
    @classmethod
    def timezone_required(cls, v):
        if v.tzinfo is None:
            raise ValueError("Provide a timestamp with a timezone, for example +05:30.")
        return v

class PoolIn(StrictModel):
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=600)

class MemberIn(StrictModel):
    candidate_ids: list[int] = Field(min_length=1, max_length=100)

class SavedSearchIn(StrictModel):
    name: str = Field(min_length=2, max_length=120)
    filters: SearchFilters
    shared: bool = False

class JobIn(StrictModel):
    title: str = Field(min_length=2, max_length=200)
    client: str = Field(min_length=2, max_length=200)
    description: str = Field(default="", max_length=20000)
    required_skills: list[str] = Field(default_factory=list, max_length=40)
    experience_min: float | None = Field(default=None, ge=0, le=70)
    experience_max: float | None = Field(default=None, ge=0, le=70)
    city_id: int | None = Field(default=None, gt=0)
    status: Literal["open", "on_hold", "closed"] = "open"
    @model_validator(mode="after")
    def ordered(self):
        if self.experience_min is not None and self.experience_max is not None and self.experience_min > self.experience_max:
            raise ValueError("Minimum experience exceeds maximum.")
        if any(not s.strip() or len(s) > 100 for s in self.required_skills):
            raise ValueError("Skills must contain 1-100 characters.")
        return self

class ApplicationIn(StrictModel):
    candidate_id: int = Field(gt=0)
    job_id: int = Field(gt=0)
    stage: Stage = "submitted"
    note: str = Field(default="", max_length=3000)

class StageIn(StrictModel):
    stage: Stage
    note: str | None = Field(default=None, max_length=3000)

class SettingsIn(StrictModel):
    brand_name: str = Field(min_length=2, max_length=80)
    organization: str = Field(min_length=2, max_length=160)
    ai_enabled: bool = False
    ai_model: str = Field(default="qwen2.5:7b", pattern=r"^[a-zA-Z0-9_./:-]{1,120}$")
    semantic_enabled: bool = False
    embedding_model: str = Field(default="nomic-embed-text", pattern=r"^[a-zA-Z0-9_./:-]{1,120}$")
    stale_days: int = Field(default=90, ge=7, le=730)
    retention_days: int = Field(default=730, ge=1, le=3650)

class AIRequest(StrictModel):
    prompt: str = Field(min_length=3, max_length=2000)
    use_ai: bool = True
    reviewed_filters: SearchFilters | None = None

class AIPlan(StrictModel):
    skills: list[str] = Field(default_factory=list, max_length=30)
    skill_mode: Literal["all", "any"] = "all"
    experience_min: float | None = Field(default=None, ge=0, le=70)
    experience_max: float | None = Field(default=None, ge=0, le=70)
    country: str | None = Field(default=None, max_length=100)
    city: str | None = Field(default=None, max_length=160)
    headline: str = Field(default="", max_length=200)
    notice_max: int | None = Field(default=None, ge=0, le=730)
    work_mode: Literal["remote", "hybrid", "onsite", "flexible"] | None = None
    source: str | None = Field(default=None, max_length=80)

class SummaryDraft(StrictModel):
    summary: str = Field(max_length=1800)
    skills: list[dict[str, str]] = Field(default_factory=list, max_length=30)
    missing_information: list[str] = Field(default_factory=list, max_length=15)
