from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=160)
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=6, max_length=128)


class LoginRequest(BaseModel):
    email: str
    password: str


class ProfileUpdateRequest(BaseModel):
    full_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    location: Optional[str] = None
    date_of_birth: Optional[str] = None
    nationality: Optional[str] = None
    category: Optional[str] = None
    pwd_status: Optional[bool] = None
    degree: Optional[str] = None
    branch: Optional[str] = None
    branch_aliases: Optional[List[str]] = None
    institution: Optional[str] = None
    cgpa: Optional[float] = None
    cgpa_scale: Optional[float] = None
    graduation_year: Optional[int] = None
    experience_years: Optional[float] = None
    exam_scores: Optional[Dict[str, Any]] = None
    skills: Optional[List[str]] = None
    target_roles: Optional[List[str]] = None
    preferred_locations: Optional[List[str]] = None
    work_modes: Optional[List[str]] = None
    expected_ctc_lpa: Optional[float] = None
    portal_links: Optional[Dict[str, Any]] = None
    resume_variants: Optional[List[Dict[str, Any]]] = None
    projects: Optional[List[Dict[str, Any]]] = None
    qa_bank: Optional[List[Dict[str, Any]]] = None
    verification_status: Optional[str] = None


class ProfileResponse(BaseModel):
    id: str
    full_name: str
    email: str
    phone: Optional[str]
    location: Optional[str]
    date_of_birth: Optional[str]
    nationality: Optional[str]
    category: str
    pwd_status: bool
    degree: Optional[str]
    branch: Optional[str]
    branch_aliases: List[str]
    institution: Optional[str]
    cgpa: Optional[float]
    cgpa_scale: float
    graduation_year: Optional[int]
    experience_years: float
    exam_scores: Dict[str, Any]
    skills: List[str]
    target_roles: List[str]
    preferred_locations: List[str]
    work_modes: List[str]
    expected_ctc_lpa: Optional[float]
    portal_links: Dict[str, Any]
    resume_variants: List[Dict[str, Any]]
    projects: List[Dict[str, Any]]
    qa_bank: List[Dict[str, Any]]
    verification_status: str
    fact_provenance: Dict[str, Any]
    chunk_count: int = 0
    document_count: int = 0


class RAGSearchRequest(BaseModel):
    query: str
    top_k: int = Field(default=6, ge=1, le=20)
    chunk_types: Optional[List[str]] = None


class JobResponse(BaseModel):
    id: str
    external_hash: str
    title: str
    organization: str
    sector: str
    source_platform: str
    apply_url: str
    official_pdf_url: Optional[str]
    location: str
    work_mode: str
    compensation_text: Optional[str]
    description_raw: str
    structured_details: Dict[str, Any]
    deadline_at: Optional[datetime]
    eligibility_status: str
    eligibility_reasoning: List[Dict[str, Any]]
    match_score: float
    score_breakdown: Dict[str, Any]
    priority_score: float
    matched_skills: List[str]
    missing_skills: List[str]
    discovered_at: datetime
    application_status: Optional[str] = None
    application_id: Optional[str] = None


class ApplicationCreateRequest(BaseModel):
    job_id: str
    status: str = "SAVED"
    resume_variant: Optional[str] = None
    notes: Optional[str] = None


class ApplicationStatusUpdateRequest(BaseModel):
    status: str
    notes: Optional[str] = None
    applied_at: Optional[datetime] = None


class TailorRequest(BaseModel):
    resume_variant: Optional[str] = None


class PrepKitRequest(BaseModel):
    focus_area: Optional[str] = None


class MockAnswerEvalRequest(BaseModel):
    question: str
    user_answer: str


class EmailIngestRequest(BaseModel):
    gmail_message_id: Optional[str] = None
    sender: str
    subject: str
    body: str
    received_at: Optional[datetime] = None


class ExtensionAutofillRequest(BaseModel):
    page_url: str
    job_id: Optional[str] = None
    detected_fields: List[str] = Field(default_factory=list)


class ExtensionConfirmSubmitRequest(BaseModel):
    job_id: Optional[str] = None
    page_url: str
    portal: str
    human_approved: bool = False
    notes: Optional[str] = None


class ExtensionClipJobRequest(BaseModel):
    title: str
    organization: str
    page_url: str
    portal: str
    location: str = "India"
    work_mode: str = "HYBRID"
    sector: str = "PRIVATE_MNC"
    description_raw: str = ""


class NotificationPreferenceUpdateRequest(BaseModel):
    email_alerts_enabled: Optional[bool] = None
    alert_sectors: Optional[List[str]] = None
    include_likely_eligible: Optional[bool] = None
    min_match_score: Optional[int] = Field(default=None, ge=0, le=100)
    cadence: Optional[str] = Field(default=None, pattern="^(INSTANT|DAILY_DIGEST|WEEKLY_DIGEST)$")
    digest_hour_ist: Optional[int] = Field(default=None, ge=0, le=23)
    deadline_reminder_days: Optional[List[int]] = None
    quiet_hours_start: Optional[int] = Field(default=None, ge=0, le=23)
    quiet_hours_end: Optional[int] = Field(default=None, ge=0, le=23)


class NotificationPreferenceResponse(BaseModel):
    email_alerts_enabled: bool
    recipient_email: str
    alert_sectors: List[str]
    include_likely_eligible: bool
    min_match_score: int
    cadence: str
    digest_hour_ist: int
    deadline_reminder_days: List[int]
    quiet_hours_start: Optional[int]
    quiet_hours_end: Optional[int]


class JobEmailNotificationResponse(BaseModel):
    id: str
    job_id: str
    job_title: Optional[str] = None
    organization: Optional[str] = None
    alert_type: str
    recipient_email: str
    provider_used: str
    provider_message_id: Optional[str] = None
    status: str
    error_message: Optional[str] = None
    sent_at: datetime

