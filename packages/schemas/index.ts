export type Sector =
  | "PRIVATE_MNC"
  | "PRIVATE_STARTUP"
  | "GOVERNMENT"
  | "PSU"
  | "PUBLIC";

export type WorkMode = "ONSITE" | "HYBRID" | "REMOTE";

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

export type EmailIntent =
  | "APPLIED"
  | "SHORTLISTED"
  | "ONLINE_ASSESSMENT"
  | "INTERVIEW"
  | "OFFER"
  | "REJECTED"
  | "OTHER";

export const SUPPORTED_APPLY_PORTALS = [
  "linkedin",
  "naukri",
  "instahyre",
  "indeed",
  "hirepro",
  "wellfound",
  "ycombinator",
  "workday",
  "greenhouse",
  "lever",
] as const;
