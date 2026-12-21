import React, { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Copy, FileUp, Lock, Search, ShieldAlert } from "lucide-react";
import { NotificationAlertsPanel } from "../components/NotificationAlertsPanel";
import { api, getStoredToken } from "../lib/api";

export function ProfilePage() {
  const qc = useQueryClient();
  const { data: profile, isLoading } = useQuery({
    queryKey: ["profile"],
    queryFn: api.getProfile,
  });
  const { data: docs = [] } = useQuery({
    queryKey: ["profile-docs"],
    queryFn: api.getDocuments,
  });
  const { data: gmailAuth } = useQuery({
    queryKey: ["gmail-auth"],
    queryFn: api.getGmailAuthUrl,
  });
  const { data: agentsStatus } = useQuery({
    queryKey: ["agents-status"],
    queryFn: api.getAgentsStatus,
  });

  const [form, setForm] = useState<any>({});
  const [saving, setSaving] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadReport, setUploadReport] = useState<any | null>(null);
  const [ragQuery, setRagQuery] = useState("hybrid RAG pgvector telemetry");
  const [ragResults, setRagResults] = useState<any[]>([]);

  useEffect(() => {
    if (profile) {
      setForm({
        full_name: profile.full_name,
        email: profile.email,
        phone: profile.phone || "",
        location: profile.location || "",
        date_of_birth: profile.date_of_birth || "",
        category: profile.category || "GENERAL",
        degree: profile.degree || "",
        branch: profile.branch || "",
        institution: profile.institution || "",
        cgpa: profile.cgpa ?? "",
        graduation_year: profile.graduation_year ?? "",
        experience_years: profile.experience_years ?? 0,
        skillsText: (profile.skills || []).join(", "),
        targetRolesText: (profile.target_roles || []).join(", "),
        github: profile.portal_links?.github || "",
        linkedin: profile.portal_links?.linkedin || "",
        portfolio: profile.portal_links?.portfolio || "",
      });
    }
  }, [profile]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await api.updateProfile({
        full_name: form.full_name,
        email: form.email,
        phone: form.phone,
        location: form.location,
        date_of_birth: form.date_of_birth,
        category: form.category,
        degree: form.degree,
        branch: form.branch,
        institution: form.institution,
        cgpa: form.cgpa ? Number(form.cgpa) : undefined,
        graduation_year: form.graduation_year ? Number(form.graduation_year) : undefined,
        experience_years: Number(form.experience_years || 0),
        skills: String(form.skillsText || "")
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        target_roles: String(form.targetRolesText || "")
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        portal_links: {
          github: form.github,
          linkedin: form.linkedin,
          portfolio: form.portfolio,
        },
      });
      qc.invalidateQueries({ queryKey: ["profile"] });
      qc.invalidateQueries({ queryKey: ["jobs"] });
    } finally {
      setSaving(false);
    }
  };

  const handleVerify = async () => {
    await api.verifyProfile();
    qc.invalidateQueries({ queryKey: ["profile"] });
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    try {
      const res = await api.uploadDocument(file, "resume");
      setUploadReport(res);
      qc.invalidateQueries({ queryKey: ["profile"] });
      qc.invalidateQueries({ queryKey: ["profile-docs"] });
    } finally {
      setUploading(false);
    }
  };

  const handleRagSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    const res = await api.ragSearch(ragQuery, 5);
    setRagResults(res.results);
  };

  if (isLoading || !profile) {
    return <div className="h-48 rounded-md border border-border bg-surface animate-pulse" />;
  }

  const isVerified = profile.verification_status === "verified";
  const extStatus = agentsStatus?.integrations?.chrome_extension?.status || "WAITING_HEARTBEAT";

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold">Master Profile Vault & Hybrid RAG</h1>
          <p className="text-xs text-muted mt-0.5">
            Source-of-truth facts with document/page provenance. Verified facts are never silently overwritten.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <span
            className={`font-mono text-xs px-2.5 py-1 rounded border flex items-center gap-1.5 ${
              isVerified
                ? "border-emerald-500/40 text-emerald-400 bg-emerald-500/5"
                : "border-amber-500/40 text-amber-400 bg-amber-500/5"
            }`}
          >
            {isVerified ? <Lock className="w-3.5 h-3.5" /> : <ShieldAlert className="w-3.5 h-3.5" />}
            {isVerified ? "VERIFIED & LOCKED" : "UNVERIFIED SEED"}
          </span>

          {!isVerified && (
            <button
              onClick={handleVerify}
              className="h-7 px-3 rounded bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-medium flex items-center gap-1.5"
            >
              <CheckCircle2 className="w-3.5 h-3.5" />
              Confirm & Lock Facts
            </button>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        {/* Profile Metadata Editor */}
        <form
          onSubmit={handleSave}
          className="lg:col-span-2 rounded-md border border-border bg-surface p-4 space-y-4"
        >
          <div className="flex items-center justify-between">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-muted">
              Eligibility & Candidate Metadata
            </h2>
            <span className="font-mono text-[11px] text-muted tabular-nums">
              {profile.chunk_count} RAG chunks · {profile.document_count} docs
            </span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
            {[
              ["Full Name", "full_name"],
              ["Email", "email"],
              ["Phone", "phone"],
              ["Location", "location"],
              ["Date of Birth (YYYY-MM-DD)", "date_of_birth"],
              ["Category (GENERAL/OBC/SC/ST/EWS)", "category"],
              ["Degree", "degree"],
              ["Branch", "branch"],
              ["Institution", "institution"],
              ["CGPA", "cgpa"],
              ["Graduation Year", "graduation_year"],
              ["Experience (Years)", "experience_years"],
            ].map(([label, key]) => (
              <label key={key} className="space-y-1">
                <span className="text-[11px] text-muted block">{label}</span>
                <input
                  value={form[key] ?? ""}
                  onChange={(e) => setForm({ ...form, [key]: e.target.value })}
                  className="w-full h-8 px-2.5 rounded border border-border bg-bg outline-none focus:border-blue-500"
                />
              </label>
            ))}
          </div>

          <div className="space-y-2.5 text-xs">
            <label className="block space-y-1">
              <span className="text-[11px] text-muted">Skills (comma separated)</span>
              <input
                value={form.skillsText ?? ""}
                onChange={(e) => setForm({ ...form, skillsText: e.target.value })}
                className="w-full h-8 px-2.5 rounded border border-border bg-bg outline-none focus:border-blue-500"
              />
            </label>
            <label className="block space-y-1">
              <span className="text-[11px] text-muted">Target Roles (comma separated)</span>
              <input
                value={form.targetRolesText ?? ""}
                onChange={(e) => setForm({ ...form, targetRolesText: e.target.value })}
                className="w-full h-8 px-2.5 rounded border border-border bg-bg outline-none focus:border-blue-500"
              />
            </label>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
            {[
              ["GitHub URL", "github"],
              ["LinkedIn URL", "linkedin"],
              ["Portfolio URL", "portfolio"],
            ].map(([label, key]) => (
              <label key={key} className="space-y-1">
                <span className="text-[11px] text-muted block">{label}</span>
                <input
                  value={form[key] ?? ""}
                  onChange={(e) => setForm({ ...form, [key]: e.target.value })}
                  className="w-full h-8 px-2.5 rounded border border-border bg-bg outline-none focus:border-blue-500"
                />
              </label>
            ))}
          </div>

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={saving}
              className="h-8 px-4 rounded bg-blue-600 hover:bg-blue-500 text-white text-xs font-medium disabled:opacity-50"
            >
              {saving ? "Saving & Re-scoring..." : "Save & Re-evaluate Jobs"}
            </button>
          </div>
        </form>

        {/* Right Column: Upload, Connected Accounts & RAG Tester */}
        <div className="space-y-4">
          <div className="rounded-md border border-border bg-surface p-4 space-y-3">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-muted">
              Ingest Resume / Transcript (PDF/DOCX)
            </h2>
            <label className="flex items-center justify-center gap-2 h-20 rounded border border-dashed border-border bg-bg hover:bg-hover cursor-pointer text-xs text-muted">
              <FileUp className="w-4 h-4" />
              <span>{uploading ? "Parsing & Chunking..." : "Upload PDF or DOCX"}</span>
              <input
                type="file"
                accept=".pdf,.docx,.txt,.md"
                onChange={handleFileUpload}
                className="hidden"
              />
            </label>

            {uploadReport && (
              <div className="rounded border border-emerald-500/30 bg-emerald-500/5 p-2.5 text-[11px] space-y-1">
                <div className="font-medium text-emerald-400">
                  Ingested {uploadReport.filename} ({uploadReport.page_count}p →{" "}
                  {uploadReport.chunks_created} chunks)
                </div>
                {uploadReport.added_skills?.length > 0 && (
                  <div className="text-muted">
                    Added skills: {uploadReport.added_skills.join(", ")}
                  </div>
                )}
              </div>
            )}

            {docs.length > 0 && (
              <div className="space-y-1 text-[11px]">
                <div className="text-muted font-medium">Ingested Documents:</div>
                {docs.slice(0, 4).map((d) => (
                  <div key={d.id} className="flex justify-between font-mono text-muted">
                    <span className="truncate">{d.filename}</span>
                    <span>{d.page_count}p</span>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="rounded-md border border-border bg-surface p-4 space-y-2.5">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-muted">
              Connected Accounts & Extension
            </h2>
            <div className="flex items-center justify-between text-xs">
              <div>
                <span>Gmail OAuth (Sentinel + Alerts)</span>
                {gmailAuth?.email && (
                  <div className="text-[11px] text-emerald-400 font-mono">{gmailAuth.email}</div>
                )}
              </div>
              <span
                className={`font-mono text-[11px] px-2 py-0.5 rounded border ${
                  gmailAuth?.status === "CONNECTED"
                    ? "border-emerald-500/30 text-emerald-400"
                    : gmailAuth?.status === "NEEDS_REAUTH"
                    ? "border-amber-500/30 text-amber-400"
                    : "border-border text-muted"
                }`}
              >
                {gmailAuth?.status || "DISCONNECTED"}
              </span>
            </div>
            {gmailAuth?.status === "CONNECTED" ? (
              <div className="flex gap-2">
                <button
                  onClick={async () => {
                    await api.syncSentinel();
                    qc.invalidateQueries({ queryKey: ["applications"] });
                  }}
                  className="flex-1 h-7 rounded bg-blue-600 hover:bg-blue-500 text-white text-xs font-medium"
                >
                  Sync Inbox Now
                </button>
                <button
                  onClick={async () => {
                    await api.disconnectGmail();
                    qc.invalidateQueries({ queryKey: ["gmail-auth"] });
                  }}
                  className="h-7 px-2.5 rounded border border-border hover:bg-hover text-xs text-muted"
                >
                  Disconnect
                </button>
              </div>
            ) : gmailAuth?.auth_url ? (
              <a
                href={gmailAuth.auth_url}
                className="block text-center h-7 leading-7 rounded bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-medium"
              >
                Connect Gmail OAuth
              </a>
            ) : (
              <p className="text-[11px] text-muted">{gmailAuth?.message}</p>
            )}
            <div className="flex items-center justify-between text-xs pt-1 border-t border-border">
              <span>Chrome Extension HUD</span>
              <span
                className={`font-mono text-[11px] px-2 py-0.5 rounded border ${
                  extStatus === "CONNECTED"
                    ? "border-emerald-500/30 text-emerald-400"
                    : "border-border text-muted"
                }`}
              >
                {extStatus}
              </span>
            </div>
            {getStoredToken() && (
              <div className="pt-1 flex items-center justify-between gap-2 text-[11px] text-muted">
                <span>Personal Extension Token</span>
                <button
                  type="button"
                  onClick={() => navigator.clipboard.writeText(getStoredToken() || "")}
                  className="px-2 py-0.5 rounded border border-border hover:bg-hover text-fg flex items-center gap-1 font-mono"
                >
                  <Copy className="w-3 h-3" /> Copy Token
                </button>
              </div>
            )}
          </div>

          <div className="rounded-md border border-border bg-surface p-4 space-y-2.5">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-muted">
              Hybrid RAG Retrieval Inspector
            </h2>
            <form onSubmit={handleRagSearch} className="flex gap-1.5">
              <input
                value={ragQuery}
                onChange={(e) => setRagQuery(e.target.value)}
                className="flex-1 h-7 px-2.5 rounded border border-border bg-bg text-xs outline-none"
              />
              <button
                type="submit"
                className="h-7 px-2.5 rounded border border-border hover:bg-hover text-xs flex items-center gap-1"
              >
                <Search className="w-3 h-3" /> Query
              </button>
            </form>
            <div className="space-y-2 max-h-56 overflow-y-auto">
              {ragResults.map((r) => (
                <div key={r.chunk_id} className="rounded border border-border bg-bg p-2 text-[11px]">
                  <div className="flex items-center justify-between font-mono text-muted">
                    <span>
                      {r.source_doc} · p.{r.page_number}
                    </span>
                    <span className="text-emerald-400 tabular-nums">{r.hybrid_score}</span>
                  </div>
                  <div className="font-medium mt-0.5">{r.title}</div>
                  <div className="text-muted line-clamp-2 mt-0.5">{r.content}</div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>

      <NotificationAlertsPanel gmailAuth={gmailAuth} />
    </div>
  );
}
