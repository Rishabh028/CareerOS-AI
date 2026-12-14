export const DEFAULT_API_BASE = "http://localhost:8000/api/v1";
export const DEFAULT_TOKEN = "careeros-local-extension-dev-token";

export function normalizeApiBase(raw?: string): string {
  const cleaned = (raw || DEFAULT_API_BASE).trim().replace(/\/+$/, "");
  if (!cleaned) return DEFAULT_API_BASE;
  return cleaned.endsWith("/api/v1") ? cleaned : `${cleaned}/api/v1`;
}
