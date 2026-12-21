export type Sector =
  | "PRIVATE_MNC"
  | "PRIVATE_STARTUP"
  | "GOVERNMENT"
  | "PSU"
  | "PUBLIC";

export type EligibilityStatus =
  | "ELIGIBLE"
  | "LIKELY_ELIGIBLE"
  | "NEEDS_VERIFICATION"
  | "NOT_ELIGIBLE";

export type ApplicationStatus =
  | "SAVED"
  | "APPLIED"
  | "OA_ASSIGNED"
  | "INTERVIEW"
  | "OFFER"
  | "REJECTED"
  | "GHOSTED";

export interface EligibilityEvidence {
  criterion: string;
  passed: boolean | null;
  detail: string;
}

export interface JobItem {
  id: string;
  external_hash: string;
  title: string;
  organization: string;
  sector: Sector;
  source_platform: string;
  apply_url: string;
  official_pdf_url?: string | null;
  location: string;
  work_mode: "ONSITE" | "HYBRID" | "REMOTE";
  compensation_text?: string | null;
  description_raw: string;
  structured_details: Record<string, any>;
  deadline_at?: string | null;
  eligibility_status: EligibilityStatus;
  eligibility_reasoning: EligibilityEvidence[];
  match_score: number;
  score_breakdown: Record<string, number>;
  priority_score: number;
  matched_skills: string[];
  missing_skills: string[];
  discovered_at: string;
  application_status?: ApplicationStatus | null;
  application_id?: string | null;
}

export interface UserProfile {
  id: string;
  full_name: string;
  email: string;
  phone?: string | null;
  location?: string | null;
  date_of_birth?: string | null;
  nationality?: string | null;
  category: string;
  pwd_status: boolean;
  degree?: string | null;
  branch?: string | null;
  branch_aliases: string[];
  institution?: string | null;
  cgpa?: number | null;
  cgpa_scale: number;
  graduation_year?: number | null;
  experience_years: number;
  exam_scores: Record<string, any>;
  skills: string[];
  target_roles: string[];
  preferred_locations: string[];
  work_modes: string[];
  expected_ctc_lpa?: number | null;
  portal_links: Record<string, string>;
  resume_variants: Array<{ key: string; label: string; summary: string }>;
  projects: Array<{
    title: string;
    role?: string;
    tech_stack: string[];
    description: string;
    metrics?: string;
  }>;
  qa_bank: Array<{ question: string; answer: string }>;
  verification_status: string;
  fact_provenance: Record<string, any>;
  chunk_count: number;
  document_count: number;
}

export interface EmailEventItem {
  id: string;
  subject: string;
  sender: string;
  classified_intent: string;
  extracted_deadline?: string | null;
  action_url?: string | null;
  summary: string;
  received_at: string;
}

export interface ApplicationItem {
  id: string;
  job_id: string;
  status: ApplicationStatus;
  resume_variant: string;
  tailored_resume_url?: string | null;
  cover_letter_text?: string | null;
  screening_answers: Array<{ question: string; answer: string }>;
  outreach_note?: string | null;
  prep_kit: Record<string, any>;
  applied_at?: string | null;
  last_email_sync_at?: string | null;
  notes?: string | null;
  updated_at: string;
  job: JobItem;
  email_events: EmailEventItem[];
}

export interface NotificationPreference {
  email_alerts_enabled: boolean;
  recipient_email: string;
  alert_sectors: Sector[];
  include_likely_eligible: boolean;
  min_match_score: number;
  cadence: "INSTANT" | "DAILY_DIGEST" | "WEEKLY_DIGEST";
  digest_hour_ist: number;
  deadline_reminder_days: number[];
  quiet_hours_start?: number | null;
  quiet_hours_end?: number | null;
}

export interface JobEmailNotificationItem {
  id: string;
  job_id: string;
  job_title?: string | null;
  organization?: string | null;
  alert_type: string;
  recipient_email: string;
  provider_used: string;
  provider_message_id?: string | null;
  status: "SENT" | "FAILED";
  error_message?: string | null;
  sent_at: string;
}
