"""Relational application model. No external account, document or queue store."""
from datetime import date, datetime
import json
from sqlalchemy import (String, Text, Integer, Float, Boolean, Date, ForeignKey, JSON,
                        LargeBinary, UniqueConstraint, CheckConstraint, Index)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import UserDefinedType
from sqlalchemy.dialects.mysql import LONGTEXT, LONGBLOB
Text = Text().with_variant(LONGTEXT(), "mysql")
LargeBinary = LargeBinary().with_variant(LONGBLOB(), "mysql")
from .db import Base, UTCDateTime, utcnow

class Vector768(UserDefinedType):
    cache_ok = True
    def get_col_spec(self, **kw):
        return "vector(768)"
    def bind_processor(self, dialect):
        return lambda v: json.dumps(v) if v is not None else None
    def result_processor(self, dialect, coltype):
        return lambda v: json.loads(v) if isinstance(v, str) else v

class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

class User(TimestampMixin, Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    full_name: Mapped[str] = mapped_column(String(160))
    password_hash: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(String(20), default="recruiter")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    force_password_change: Mapped[bool] = mapped_column(Boolean, default=False)
    mfa_secret: Mapped[str | None] = mapped_column(Text)
    mfa_last_step: Mapped[int] = mapped_column(Integer, default=-1)
    last_login: Mapped[datetime | None] = mapped_column(UTCDateTime)
    __table_args__ = (CheckConstraint("role IN ('admin','recruiter','viewer')", name="user_role"),)

class LoginSession(Base):
    __tablename__ = "login_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    last_seen: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    pending_mfa: Mapped[str | None] = mapped_column(Text)
    user: Mapped[User] = relationship()

class RateBucket(Base):
    __tablename__ = "rate_buckets"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    window_start: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    count: Mapped[int] = mapped_column(Integer, default=0)

class WorkspaceSettings(Base):
    __tablename__ = "workspace_settings"
    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    brand_name: Mapped[str] = mapped_column(String(80), default="Talent Atlas")
    organization: Mapped[str] = mapped_column(String(160), default="Recruitment workspace")
    ai_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    ai_model: Mapped[str] = mapped_column(String(120), default="qwen2.5:7b")
    embedding_model: Mapped[str] = mapped_column(String(120), default="nomic-embed-text")
    semantic_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    stale_days: Mapped[int] = mapped_column(Integer, default=90)
    retention_days: Mapped[int] = mapped_column(Integer, default=730)
    geo_manifest: Mapped[dict] = mapped_column(JSON, default=dict)
    __table_args__ = (CheckConstraint("id = 1", name="one_workspace"),)

class Country(Base):
    __tablename__ = "countries"
    code: Mapped[str] = mapped_column(String(2), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), index=True)
    phone_code: Mapped[str] = mapped_column(String(12), default="")

class Region(Base):
    __tablename__ = "regions"
    id: Mapped[int] = mapped_column(primary_key=True)
    country_code: Mapped[str] = mapped_column(ForeignKey("countries.code"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    code: Mapped[str] = mapped_column(String(32), default="")
    external_id: Mapped[int | None] = mapped_column(Integer, unique=True)
    __table_args__ = (Index("region_country_name", "country_code", "name"),)

class City(Base):
    __tablename__ = "cities"
    id: Mapped[int] = mapped_column(primary_key=True)
    country_code: Mapped[str] = mapped_column(ForeignKey("countries.code"), index=True)
    region_id: Mapped[int | None] = mapped_column(ForeignKey("regions.id"), index=True)
    name: Mapped[str] = mapped_column(String(180), index=True)
    aliases: Mapped[str] = mapped_column(Text, default="")
    external_id: Mapped[int | None] = mapped_column(Integer, unique=True)
    region: Mapped[Region | None] = relationship()
    country: Mapped[Country] = relationship()
    __table_args__ = (Index("city_country_name", "country_code", "name"),)

class Source(Base):
    __tablename__ = "sources"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    is_referral: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)

class Skill(Base):
    __tablename__ = "skills"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    normalized: Mapped[str] = mapped_column(String(100), unique=True)
    aliases: Mapped[list] = mapped_column(JSON, default=list)

class Candidate(TimestampMixin, Base):
    __tablename__ = "candidates"
    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(String(160), index=True)
    email: Mapped[str | None] = mapped_column(String(254), index=True)
    phone: Mapped[str] = mapped_column(String(40), default="", index=True)
    headline: Mapped[str] = mapped_column(String(300), default="")
    current_title: Mapped[str] = mapped_column(String(160), default="")
    current_company: Mapped[str] = mapped_column(String(160), default="")
    experience_years: Mapped[float | None] = mapped_column(Float)
    country_code: Mapped[str | None] = mapped_column(ForeignKey("countries.code"), index=True)
    region_id: Mapped[int | None] = mapped_column(ForeignKey("regions.id"), index=True)
    city_id: Mapped[int | None] = mapped_column(ForeignKey("cities.id"), index=True)
    location_note: Mapped[str] = mapped_column(String(200), default="")
    work_mode: Mapped[str] = mapped_column(String(20), default="flexible")
    willing_to_relocate: Mapped[bool] = mapped_column(Boolean, default=False)
    notice_days: Mapped[int | None] = mapped_column(Integer)
    available_from: Mapped[date | None] = mapped_column(Date)
    current_salary: Mapped[float | None] = mapped_column(Float)
    expected_salary: Mapped[float | None] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    salary_period: Mapped[str] = mapped_column(String(10), default="annual")
    employment_type: Mapped[str] = mapped_column(String(30), default="permanent")
    education: Mapped[str] = mapped_column(String(300), default="")
    languages: Mapped[str] = mapped_column(String(300), default="")
    linkedin_url: Mapped[str] = mapped_column(String(500), default="")
    portfolio_url: Mapped[str] = mapped_column(String(500), default="")
    summary: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(24), default="new", index=True)
    source_id: Mapped[int | None] = mapped_column(ForeignKey("sources.id"), index=True)
    source_detail: Mapped[str] = mapped_column(String(500), default="")
    referred_by_name: Mapped[str] = mapped_column(String(160), default="")
    referred_by_email: Mapped[str] = mapped_column(String(254), default="")
    referred_by_phone: Mapped[str] = mapped_column(String(40), default="")
    consent_status: Mapped[str] = mapped_column(String(24), default="unrecorded")
    consent_recorded_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    retention_until: Mapped[date | None] = mapped_column(Date, index=True)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    latest_resume_at: Mapped[datetime | None] = mapped_column(UTCDateTime, index=True)
    resume_updated_date: Mapped[date | None] = mapped_column(Date, index=True)
    last_contacted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    archived_at: Mapped[datetime | None] = mapped_column(UTCDateTime, index=True)
    legacy_details: Mapped[dict | None] = mapped_column(JSON, default=dict)
    legacy_code: Mapped[str] = mapped_column(String(80), default="")
    search_document: Mapped[str] = mapped_column(Text, default="")
    row_version: Mapped[int] = mapped_column(Integer, default=1)
    city: Mapped[City | None] = relationship()
    region: Mapped[Region | None] = relationship()
    country: Mapped[Country | None] = relationship()
    source: Mapped[Source | None] = relationship()
    owner: Mapped[User | None] = relationship(foreign_keys=[owner_id])
    skills: Mapped[list[Skill]] = relationship(secondary="candidate_skills", lazy="selectin")
    preferred_cities: Mapped[list[City]] = relationship(secondary="candidate_locations", lazy="selectin")
    __table_args__ = (
        CheckConstraint("experience_years IS NULL OR (experience_years >= 0 AND experience_years <= 70)", name="experience_range"),
        CheckConstraint("notice_days IS NULL OR (notice_days >= 0 AND notice_days <= 730)", name="notice_range"),
        CheckConstraint("status IN ('new','contacted','screening','shortlisted','interview','offer','hired','on_hold','not_interested','active','submitted','joined','offered','rejected')", name="candidate_status"),
        Index("candidate_country_experience", "country_code", "experience_years"),
    )
    @property
    def code(self):
        return f"TA-{self.id:06d}"

class CandidateEmailLock(Base):
    __tablename__ = "candidate_email_locks"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)

class CandidateSkill(Base):
    __tablename__ = "candidate_skills"
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id", ondelete="CASCADE"), primary_key=True)
    skill_id: Mapped[int] = mapped_column(ForeignKey("skills.id"), primary_key=True)

class CandidateLocation(Base):
    __tablename__ = "candidate_locations"
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id", ondelete="CASCADE"), primary_key=True)
    city_id: Mapped[int] = mapped_column(ForeignKey("cities.id"), primary_key=True)

class Resume(TimestampMixin, Base):
    __tablename__ = "resumes"
    id: Mapped[int] = mapped_column(primary_key=True)
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(120))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    blob: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    document_type: Mapped[str] = mapped_column(String(40), default="resume")
    document_date: Mapped[date | None] = mapped_column(Date)
    source_id: Mapped[int | None] = mapped_column(ForeignKey("sources.id"))
    source_detail: Mapped[str] = mapped_column(String(500), default="")
    referral_name: Mapped[str] = mapped_column(String(160), default="")
    referral_email: Mapped[str] = mapped_column(String(254), default="")
    referral_phone: Mapped[str] = mapped_column(String(40), default="")
    uploaded_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    scan_status: Mapped[str] = mapped_column(String(24), default="pending")
    parse_status: Mapped[str] = mapped_column(String(24), default="queued", index=True)
    parse_message: Mapped[str] = mapped_column(String(500), default="")
    parsed_text: Mapped[str] = mapped_column(Text, default="", deferred=True)
    parsed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    ai_summary: Mapped[dict] = mapped_column(JSON, default=dict)
    source: Mapped[Source | None] = relationship()
    uploaded_by: Mapped[User | None] = relationship()
    __table_args__ = (UniqueConstraint("candidate_id", "version", name="resume_version_unique"),
                      UniqueConstraint("candidate_id", "sha256", name="resume_duplicate_unique"),
                      Index("one_primary_resume", "candidate_id", unique=True,
                            postgresql_where=is_primary.is_(True), sqlite_where=is_primary.is_(True)).ddl_if(dialect=("postgresql", "sqlite")))

class CandidateEmbedding(Base):
    __tablename__ = "candidate_embeddings"
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id", ondelete="CASCADE"), primary_key=True)
    embedding: Mapped[list | None] = mapped_column(JSON().with_variant(Vector768(), "postgresql"))
    model: Mapped[str] = mapped_column(String(120))
    document_hash: Mapped[str] = mapped_column(String(64))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

class Note(TimestampMixin, Base):
    __tablename__ = "notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(24), default="general")
    body: Mapped[str] = mapped_column(Text)
    author: Mapped[User | None] = relationship()

class Reminder(TimestampMixin, Base):
    __tablename__ = "reminders"
    id: Mapped[int] = mapped_column(primary_key=True)
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id", ondelete="CASCADE"), index=True)
    assigned_to_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    due_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    candidate: Mapped[Candidate] = relationship()
    assignee: Mapped[User] = relationship()

class Pool(TimestampMixin, Base):
    __tablename__ = "pools"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    description: Mapped[str] = mapped_column(String(600), default="")
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    members: Mapped[list[Candidate]] = relationship(secondary="pool_members", lazy="selectin")

class PoolMember(Base):
    __tablename__ = "pool_members"
    pool_id: Mapped[int] = mapped_column(ForeignKey("pools.id", ondelete="CASCADE"), primary_key=True)
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id", ondelete="CASCADE"), primary_key=True)
    added_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

class SavedSearch(TimestampMixin, Base):
    __tablename__ = "saved_searches"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    filters: Mapped[dict] = mapped_column(JSON)
    shared: Mapped[bool] = mapped_column(Boolean, default=False)

class Job(TimestampMixin, Base):
    __tablename__ = "jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    client: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    required_skills: Mapped[list] = mapped_column(JSON, default=list)
    experience_min: Mapped[float | None] = mapped_column(Float)
    experience_max: Mapped[float | None] = mapped_column(Float)
    city_id: Mapped[int | None] = mapped_column(ForeignKey("cities.id"))
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(24), default="open")
    city: Mapped[City | None] = relationship()

class Application(TimestampMixin, Base):
    __tablename__ = "applications"
    id: Mapped[int] = mapped_column(primary_key=True)
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"), index=True)
    stage: Mapped[str] = mapped_column(String(24), default="submitted", index=True)
    note: Mapped[str] = mapped_column(Text, default="")
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    candidate: Mapped[Candidate] = relationship()
    job: Mapped[Job] = relationship()
    __table_args__ = (UniqueConstraint("candidate_id", "job_id", name="one_application_per_job"),
                      CheckConstraint("stage IN ('submitted','screening','shortlisted','interview','offer','hired','rejected','withdrawn')", name="application_stage"))

class ApplicationEvent(Base):
    __tablename__ = "application_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"), index=True)
    stage: Mapped[str] = mapped_column(String(24))
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

class ImportBatch(TimestampMixin, Base):
    __tablename__ = "import_batches"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    filename: Mapped[str] = mapped_column(String(255))
    csv_blob: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    zip_blob: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    mode: Mapped[str] = mapped_column(String(12), default="create")
    dry_run: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(24), default="queued")
    total: Mapped[int] = mapped_column(Integer, default=0)
    succeeded: Mapped[int] = mapped_column(Integer, default=0)
    failed: Mapped[int] = mapped_column(Integer, default=0)
    message: Mapped[str] = mapped_column(String(600), default="")

class ImportRow(Base):
    __tablename__ = "import_rows"
    id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("import_batches.id", ondelete="CASCADE"), index=True)
    line_number: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(24))
    message: Mapped[str] = mapped_column(String(600), default="")
    candidate_id: Mapped[int | None] = mapped_column(ForeignKey("candidates.id", ondelete="SET NULL"))
    __table_args__ = (UniqueConstraint("batch_id", "line_number", name="one_import_line"),)

class WorkItem(TimestampMixin, Base):
    __tablename__ = "work_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(32))
    payload: Mapped[dict] = mapped_column(JSON)
    dedupe_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    status: Mapped[str] = mapped_column(String(24), default="queued", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    available_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    locked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    locked_by: Mapped[str | None] = mapped_column(String(100))
    error: Mapped[str] = mapped_column(String(600), default="")

class WorkerHeartbeat(Base):
    __tablename__ = "worker_heartbeats"
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    last_seen: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    action: Mapped[str] = mapped_column(String(80), index=True)
    entity_type: Mapped[str] = mapped_column(String(50))
    entity_id: Mapped[str] = mapped_column(String(100), default="")
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    actor: Mapped[User | None] = relationship()

class SearchEvent(Base):
    __tablename__ = "search_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    filter_keys: Mapped[list] = mapped_column(JSON, default=list)
    result_count: Mapped[int] = mapped_column(Integer)
    duration_ms: Mapped[float] = mapped_column(Float)
    mode: Mapped[str] = mapped_column(String(20), default="structured")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)

class LegacyMapping(Base):
    __tablename__ = "legacy_mappings"
    id: Mapped[int] = mapped_column(primary_key=True)
    entity: Mapped[str] = mapped_column(String(50))
    old_id: Mapped[str] = mapped_column(String(100))
    new_id: Mapped[int] = mapped_column(Integer)
    __table_args__ = (UniqueConstraint("entity", "old_id", name="one_legacy_mapping"),)

# Keep Unicode geography/resume metadata intact even on MySQL installations
# whose database default is latin1. New tables never inherit that default.
for _table in Base.metadata.tables.values():
    _table.dialect_options['mysql'].update(charset='utf8mb4', collate='utf8mb4_unicode_ci', engine='InnoDB')
