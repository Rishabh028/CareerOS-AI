from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, List, Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

try:
    from pgvector.sqlalchemy import Vector
except ImportError:  # pragma: no cover
    Vector = None


class Base(DeclarativeBase):
    pass


class JSONDictType(TypeDecorator):
    """Uses PostgreSQL JSONB in production and TEXT-backed JSON in SQLite test environments."""

    impl = Text
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            return dialect.type_descriptor(JSONB())
        return dialect.type_descriptor(Text())

    def process_bind_param(self, value, dialect):
        if dialect.name == "postgresql":
            return value
        if value is None:
            return None
        return json.dumps(value)

    def process_result_value(self, value, dialect):
        if dialect.name == "postgresql":
            return value
        if value is None:
            return None
        if isinstance(value, (dict, list)):
            return value
        return json.loads(value)


class EmbeddingVectorType(TypeDecorator):
    """Uses pgvector Vector(dim) on PostgreSQL and JSON float arrays on SQLite."""

    impl = Text
    cache_ok = True

    def __init__(self, dim: int = 768):
        super().__init__()
        self.dim = dim

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql" and Vector is not None:
            return dialect.type_descriptor(Vector(self.dim))
        return dialect.type_descriptor(Text())

    def process_bind_param(self, value: Optional[List[float]], dialect):
        if value is None:
            return None
        if dialect.name == "postgresql" and Vector is not None:
            return value
        return json.dumps([float(x) for x in value])

    def process_result_value(self, value: Any, dialect):
        if value is None:
            return None
        if isinstance(value, list):
            return [float(x) for x in value]
        if isinstance(value, str):
            return [float(x) for x in json.loads(value)]
        return list(value)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    email: Mapped[str] = mapped_column(String(200), nullable=False, unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="user")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class UserProfile(Base):
    __tablename__ = "user_profile"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True
    )
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    email: Mapped[str] = mapped_column(String(200), nullable=False)
    phone: Mapped[Optional[str]] = mapped_column(String(40))
    location: Mapped[Optional[str]] = mapped_column(String(160))
    date_of_birth: Mapped[Optional[str]] = mapped_column(String(20))
    nationality: Mapped[Optional[str]] = mapped_column(String(80), default="Indian")
    category: Mapped[str] = mapped_column(String(32), default="GENERAL")
    pwd_status: Mapped[bool] = mapped_column(Boolean, default=False)

    degree: Mapped[Optional[str]] = mapped_column(String(80))
    branch: Mapped[Optional[str]] = mapped_column(String(160))
    branch_aliases: Mapped[list] = mapped_column(JSONDictType, default=list)
    institution: Mapped[Optional[str]] = mapped_column(String(200))
    cgpa: Mapped[Optional[float]] = mapped_column(Float)
    cgpa_scale: Mapped[float] = mapped_column(Float, default=10.0)
    graduation_year: Mapped[Optional[int]] = mapped_column(Integer)
    experience_years: Mapped[float] = mapped_column(Float, default=0.0)

    exam_scores: Mapped[dict] = mapped_column(JSONDictType, default=dict)
    skills: Mapped[list] = mapped_column(JSONDictType, default=list)
    target_roles: Mapped[list] = mapped_column(JSONDictType, default=list)
    preferred_locations: Mapped[list] = mapped_column(JSONDictType, default=list)
    work_modes: Mapped[list] = mapped_column(JSONDictType, default=list)
    expected_ctc_lpa: Mapped[Optional[float]] = mapped_column(Float)
    portal_links: Mapped[dict] = mapped_column(JSONDictType, default=dict)
    resume_variants: Mapped[list] = mapped_column(JSONDictType, default=list)
    projects: Mapped[list] = mapped_column(JSONDictType, default=list)
    qa_bank: Mapped[list] = mapped_column(JSONDictType, default=list)

    # Tracks unverified vs user-confirmed fields with source provenance
    verification_status: Mapped[str] = mapped_column(String(32), default="unverified")
    fact_provenance: Mapped[dict] = mapped_column(JSONDictType, default=dict)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    chunks: Mapped[List["ProfileChunk"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan"
    )
    documents: Mapped[List["ProfileDocument"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan"
    )


class ProfileDocument(Base):
    __tablename__ = "profile_documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    profile_id: Mapped[str] = mapped_column(ForeignKey("user_profile.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    doc_type: Mapped[str] = mapped_column(String(48), default="resume")
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    storage_path: Mapped[str] = mapped_column(String(500), nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, default=1)
    extracted_facts: Mapped[dict] = mapped_column(JSONDictType, default=dict)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    profile: Mapped["UserProfile"] = relationship(back_populates="documents")


class ProfileChunk(Base):
    __tablename__ = "profile_chunks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    profile_id: Mapped[str] = mapped_column(ForeignKey("user_profile.id", ondelete="CASCADE"), index=True)
    chunk_type: Mapped[str] = mapped_column(String(48), index=True)  # resume, project, qa, certificate, transcript
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source_doc: Mapped[str] = mapped_column(String(255), nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, default=1)
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    metadata_json: Mapped[dict] = mapped_column(JSONDictType, default=dict)
    embedding: Mapped[Optional[List[float]]] = mapped_column(EmbeddingVectorType(768))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    profile: Mapped["UserProfile"] = relationship(back_populates="chunks")


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        UniqueConstraint("external_hash", name="uq_jobs_external_hash"),
        Index("ix_jobs_sector_eligibility", "sector", "eligibility_status"),
        Index("ix_jobs_match_deadline", "match_score", "deadline_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    external_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    canonical_url: Mapped[Optional[str]] = mapped_column(Text, index=True)
    discovery_tier: Mapped[str] = mapped_column(String(32), default="curated")
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    organization: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    sector: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    source_platform: Mapped[str] = mapped_column(String(64), nullable=False)
    apply_url: Mapped[str] = mapped_column(Text, nullable=False)
    official_pdf_url: Mapped[Optional[str]] = mapped_column(Text)
    location: Mapped[str] = mapped_column(String(160), default="India")
    work_mode: Mapped[str] = mapped_column(String(24), default="HYBRID")
    compensation_text: Mapped[Optional[str]] = mapped_column(String(160))
    description_raw: Mapped[str] = mapped_column(Text, nullable=False)
    structured_details: Mapped[dict] = mapped_column(JSONDictType, default=dict)

    deadline_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), index=True)
    eligibility_status: Mapped[str] = mapped_column(String(32), default="NEEDS_VERIFICATION", index=True)
    eligibility_reasoning: Mapped[list] = mapped_column(JSONDictType, default=list)

    match_score: Mapped[float] = mapped_column(Float, default=0.0, index=True)
    score_breakdown: Mapped[dict] = mapped_column(JSONDictType, default=dict)
    priority_score: Mapped[float] = mapped_column(Float, default=0.0, index=True)
    matched_skills: Mapped[list] = mapped_column(JSONDictType, default=list)
    missing_skills: Mapped[list] = mapped_column(JSONDictType, default=list)
    embedding: Mapped[Optional[List[float]]] = mapped_column(EmbeddingVectorType(768))

    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    applications: Mapped[List["Application"]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )


class UserJobScore(Base):
    __tablename__ = "user_job_scores"
    __table_args__ = (
        UniqueConstraint("user_id", "job_id", name="uq_user_job_scores_user_job"),
        Index("ix_user_job_scores_user_elig", "user_id", "eligibility_status"),
        Index("ix_user_job_scores_user_prio", "user_id", "priority_score"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    eligibility_status: Mapped[str] = mapped_column(String(32), default="NEEDS_VERIFICATION")
    eligibility_reasoning: Mapped[list] = mapped_column(JSONDictType, default=list)
    match_score: Mapped[float] = mapped_column(Float, default=0.0)
    score_breakdown: Mapped[dict] = mapped_column(JSONDictType, default=dict)
    priority_score: Mapped[float] = mapped_column(Float, default=0.0)
    matched_skills: Mapped[list] = mapped_column(JSONDictType, default=list)
    missing_skills: Mapped[list] = mapped_column(JSONDictType, default=list)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (
        UniqueConstraint("user_id", "job_id", name="uq_applications_user_job"),
        Index("ix_applications_user_status", "user_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[Optional[str]] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="SAVED")
    resume_variant: Mapped[str] = mapped_column(String(64), default="software_ai")
    tailored_resume_url: Mapped[Optional[str]] = mapped_column(String(500))
    cover_letter_text: Mapped[Optional[str]] = mapped_column(Text)
    screening_answers: Mapped[list] = mapped_column(JSONDictType, default=list)
    outreach_note: Mapped[Optional[str]] = mapped_column(Text)
    prep_kit: Mapped[dict] = mapped_column(JSONDictType, default=dict)
    applied_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    last_email_sync_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    notes: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    job: Mapped["Job"] = relationship(back_populates="applications")
    email_events: Mapped[List["EmailEvent"]] = relationship(
        back_populates="application", cascade="all, delete-orphan"
    )


class EmailEvent(Base):
    __tablename__ = "email_events"
    __table_args__ = (
        UniqueConstraint("user_id", "gmail_message_id", name="uq_email_events_user_gmail_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[Optional[str]] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    application_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("applications.id", ondelete="SET NULL"), index=True
    )
    gmail_message_id: Mapped[str] = mapped_column(String(160), nullable=False)
    sender: Mapped[str] = mapped_column(String(240), nullable=False)
    subject: Mapped[str] = mapped_column(String(400), nullable=False)
    classified_intent: Mapped[str] = mapped_column(String(48), nullable=False)
    extracted_deadline: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    action_url: Mapped[Optional[str]] = mapped_column(Text)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    application: Mapped[Optional["Application"]] = relationship(back_populates="email_events")


class AgentRun(Base):
    __tablename__ = "agent_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    agent_name: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), default="COMPLETED")
    summary: Mapped[str] = mapped_column(Text, default="")
    stats_json: Mapped[dict] = mapped_column(JSONDictType, default=dict)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class IntegrationState(Base):
    __tablename__ = "integration_state"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    status: Mapped[str] = mapped_column(String(32), default="DISCONNECTED")
    metadata_json: Mapped[dict] = mapped_column(JSONDictType, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class JobSource(Base):
    __tablename__ = "job_sources"
    __table_args__ = (
        UniqueConstraint("url", name="uq_job_sources_url"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)  # RSS | WATCHLIST_HTML | ATS
    url: Mapped[str] = mapped_column(Text, nullable=False)
    sector: Mapped[str] = mapped_column(String(32), default="GOVERNMENT")
    organization: Mapped[str] = mapped_column(String(160), default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_content_hash: Mapped[Optional[str]] = mapped_column(String(64))
    last_checked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    last_changed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[Optional[str]] = mapped_column(Text)


class NotificationPreference(Base):
    __tablename__ = "notification_preferences"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False, index=True
    )
    email_alerts_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    recipient_email: Mapped[Optional[str]] = mapped_column(String(200))
    alert_sectors: Mapped[list] = mapped_column(JSONDictType, default=lambda: ["GOVERNMENT", "PSU", "PUBLIC"])
    include_likely_eligible: Mapped[bool] = mapped_column(Boolean, default=False)
    min_match_score: Mapped[int] = mapped_column(Integer, default=60)
    cadence: Mapped[str] = mapped_column(String(24), default="INSTANT")  # INSTANT | DAILY_DIGEST | WEEKLY_DIGEST
    digest_hour_ist: Mapped[int] = mapped_column(Integer, default=9)
    deadline_reminder_days: Mapped[list] = mapped_column(JSONDictType, default=lambda: [3, 1])
    quiet_hours_start: Mapped[Optional[int]] = mapped_column(Integer)
    quiet_hours_end: Mapped[Optional[int]] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class JobEmailNotification(Base):
    __tablename__ = "job_email_notifications"
    __table_args__ = (
        UniqueConstraint("user_id", "job_id", "alert_type", name="uq_job_email_notif_user_job_type"),
        Index("ix_job_email_notif_user_sent", "user_id", "sent_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    alert_type: Mapped[str] = mapped_column(String(32), nullable=False)  # NEW_ELIGIBLE | DEADLINE_3D | DEADLINE_1D
    recipient_email: Mapped[str] = mapped_column(String(200), nullable=False)
    provider_used: Mapped[str] = mapped_column(String(32), nullable=False)  # GMAIL_OAUTH | GMAIL_SMTP | RESEND
    provider_message_id: Mapped[Optional[str]] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(24), default="SENT")  # SENT | FAILED
    error_message: Mapped[Optional[str]] = mapped_column(Text)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
