import type {
  ApplicationItem,
  JobEmailNotificationItem,
  JobItem,
  NotificationPreference,
  UserProfile,
} from "./types";

const RAW_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8000/api/v1"
).replace(/\/+$/, "");

const BASE_URL = RAW_BASE_URL.endsWith("/api/v1")
  ? RAW_BASE_URL
  : `${RAW_BASE_URL}/api/v1`;

export const API_ORIGIN = BASE_URL.replace(/\/api\/v1$/, "");

const TOKEN_KEY = "careeros_auth_token";
const USER_KEY = "careeros_auth_user";

export interface AuthUser {
  id: string;
  email: string;
  full_name: string;
  role: string;
}

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function getStoredUser(): AuthUser | null {
  const raw = localStorage.getItem(USER_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as AuthUser;
  } catch {
    return null;
  }
}

export function setAuthSession(token: string, user: AuthUser) {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(USER_KEY, JSON.stringify(user));
  window.dispatchEvent(new Event("careeros-auth-changed"));
}

export function clearAuthSession() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
  window.dispatchEvent(new Event("careeros-auth-changed"));
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const token = getStoredToken();
  const res = await fetch(`${BASE_URL}${path}`, {
    ...init,
    headers: {
      ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(init?.headers || {}),
    },
  });
  if (res.status === 401 && !path.startsWith("/auth/login") && !path.startsWith("/auth/register")) {
    clearAuthSession();
  }
  if (!res.ok) {
    const errText = await res.text();
    throw new Error(errText || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  register: async (full_name: string, email: string, password: string) => {
    const data = await request<{ access_token: string; user: AuthUser }>("/auth/register", {
      method: "POST",
      body: JSON.stringify({ full_name, email, password }),
    });
    setAuthSession(data.access_token, data.user);
    return data;
  },
  login: async (email: string, password: string) => {
    const data = await request<{ access_token: string; user: AuthUser }>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    setAuthSession(data.access_token, data.user);
    return data;
  },
  getGoogleLoginUrl: () =>
    request<{ configured: boolean; auth_url?: string | null; message: string }>("/auth/google/url"),
  me: () => request<AuthUser>("/auth/me"),

  getProfile: () => request<UserProfile>("/profile"),
  updateProfile: (body: Partial<UserProfile>) =>
    request<UserProfile>("/profile", { method: "PUT", body: JSON.stringify(body) }),
  verifyProfile: () => request<UserProfile>("/profile/verify", { method: "POST" }),
  uploadDocument: (file: File, docType: string) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("doc_type", docType);
    return request<any>("/profile/upload", { method: "POST", body: fd });
  },
  getDocuments: () => request<any[]>("/profile/documents"),
  ragSearch: (query: string, top_k = 6) =>
    request<{ query: string; results: any[] }>("/profile/rag-search", {
      method: "POST",
      body: JSON.stringify({ query, top_k }),
    }),

  getJobs: (params: Record<string, string | number | boolean | undefined>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "" && v !== "ALL") {
        qs.set(k, String(v));
      }
    });
    return request<JobItem[]>(`/jobs?${qs.toString()}`);
  },
  getPrioritizedJobs: (limit = 15) => request<JobItem[]>(`/jobs/prioritized?limit=${limit}`),
  getJob: (jobId: string) => request<JobItem>(`/jobs/${jobId}`),
  deepScanJobPdf: (jobId: string) =>
    request<JobItem>(`/jobs/${jobId}/deep-scan-pdf`, { method: "POST" }),
  parseGovtPdf: (file: File, organization: string, sector: string, applyUrl: string) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("organization", organization);
    fd.append("sector", sector);
    fd.append("apply_url", applyUrl);
    return request<{ parsed: any; job: JobItem }>("/jobs/parse-pdf", { method: "POST", body: fd });
  },

  getApplications: () => request<ApplicationItem[]>("/applications"),
  createApplication: (job_id: string, status = "SAVED") =>
    request<{ id: string; job_id: string; status: string }>("/applications", {
      method: "POST",
      body: JSON.stringify({ job_id, status }),
    }),
  updateApplicationStatus: (appId: string, status: string, notes?: string) =>
    request<{ id: string; status: string }>(`/applications/${appId}`, {
      method: "PATCH",
      body: JSON.stringify({ status, notes }),
    }),
  tailorApplication: (jobId: string, resume_variant?: string) =>
    request<any>(`/applications/${jobId}/tailor`, {
      method: "POST",
      body: JSON.stringify({ resume_variant }),
    }),
  generatePrepKit: (jobId: string, focus_area?: string) =>
    request<any>(`/applications/${jobId}/prep-kit`, {
      method: "POST",
      body: JSON.stringify({ focus_area }),
    }),
  evaluateMockAnswer: (jobId: string, question: string, user_answer: string) =>
    request<any>(`/applications/${jobId}/mock-eval`, {
      method: "POST",
      body: JSON.stringify({ question, user_answer }),
    }),

  getEmails: () => request<any[]>("/sentinel/emails"),
  ingestEmail: (sender: string, subject: string, body: string) =>
    request<any>("/sentinel/ingest-email", {
      method: "POST",
      body: JSON.stringify({ sender, subject, body }),
    }),
  syncSentinel: () => request<any>("/sentinel/sync", { method: "POST" }),
  getGmailAuthUrl: () => request<any>("/auth/gmail/auth-url"),
  disconnectGmail: () => request<any>("/auth/gmail/disconnect", { method: "POST" }),
  getAnalytics: () => request<any>("/sentinel/analytics"),

  getAgentsStatus: () => request<any>("/agents/status"),
  runDiscoveryNow: (
    includeLiveAts = true,
    tier: "all" | "rss" | "search" | "watchlist" | "ats" = "all",
    sendAlerts = false
  ) =>
    request<any>(
      `/agents/discover?include_live_ats=${includeLiveAts}&tier=${tier}&send_alerts=${sendAlerts}`,
      { method: "POST" }
    ),
  getFilteredOutJobs: () => request<JobItem[]>("/agents/filtered-out"),

  getNotificationPreferences: () =>
    request<NotificationPreference>("/notifications/preferences"),
  updateNotificationPreferences: (body: Partial<NotificationPreference>) =>
    request<NotificationPreference>("/notifications/preferences", {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  sendTestNotification: () =>
    request<{
      ok: boolean;
      recipient_email: string;
      provider_used: string;
      message_id?: string | null;
      jobs_included: number;
      error?: string | null;
    }>("/notifications/test", { method: "POST" }),
  getNotificationHistory: () =>
    request<JobEmailNotificationItem[]>("/notifications/history"),
};
