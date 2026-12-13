import React, { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { motion } from "framer-motion";
import { BrainCircuit, Kanban, Mail, RefreshCw, Table } from "lucide-react";
import { api } from "../lib/api";
import type { ApplicationItem, ApplicationStatus } from "../lib/types";
import { PrepKitModal } from "../components/PrepKitModal";

const COLUMNS: Array<{ status: ApplicationStatus; label: string }> = [
  { status: "SAVED", label: "Saved" },
  { status: "APPLIED", label: "Applied" },
  { status: "OA_ASSIGNED", label: "Online Assessment" },
  { status: "INTERVIEW", label: "Interview" },
  { status: "OFFER", label: "Offer" },
  { status: "REJECTED", label: "Rejected" },
];

export function TrackerPage() {
  const qc = useQueryClient();
  const [view, setView] = useState<"kanban" | "table">("kanban");
  const [draggedId, setDraggedId] = useState<string | null>(null);
  const [prepTarget, setPrepTarget] = useState<{ jobId: string; title: string; org: string } | null>(
    null
  );
  const [emailFormOpen, setEmailFormOpen] = useState(false);
  const [emailSender, setEmailSender] = useState("");
  const [emailSubject, setEmailSubject] = useState("");
  const [emailBody, setEmailBody] = useState("");
  const [syncing, setSyncing] = useState(false);

  const { data: apps = [] } = useQuery({
    queryKey: ["applications"],
    queryFn: api.getApplications,
  });

  const { data: analytics } = useQuery({
    queryKey: ["analytics"],
    queryFn: api.getAnalytics,
  });

  const handleMoveStatus = async (appId: string, status: ApplicationStatus) => {
    await api.updateApplicationStatus(appId, status);
    qc.invalidateQueries({ queryKey: ["applications"] });
    qc.invalidateQueries({ queryKey: ["analytics"] });
  };

  const handleSyncSentinel = async () => {
    setSyncing(true);
    try {
      await api.syncSentinel();
      qc.invalidateQueries({ queryKey: ["applications"] });
      qc.invalidateQueries({ queryKey: ["analytics"] });
    } finally {
      setSyncing(false);
    }
  };

  const handleIngestTestEmail = async (e: React.FormEvent) => {
    e.preventDefault();
    await api.ingestEmail(emailSender, emailSubject, emailBody);
    setEmailFormOpen(false);
    setEmailSender("");
    setEmailSubject("");
    setEmailBody("");
    qc.invalidateQueries({ queryKey: ["applications"] });
    qc.invalidateQueries({ queryKey: ["analytics"] });
  };

  const funnel = analytics?.funnel || {};

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold">Live Application Tracker & Career Analytics</h1>
          <p className="text-xs text-muted mt-0.5">
            Drag-and-drop Kanban + Table synchronized with Gmail Sentinel email intelligence.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <div className="flex items-center rounded border border-border bg-surface p-0.5">
            {(["kanban", "table"] as const).map((mode) => (
              <button
                key={mode}
                onClick={() => setView(mode)}
                className={`relative px-2.5 py-1 rounded text-xs flex items-center gap-1.5 capitalize ${
                  view === mode ? "text-fg" : "text-muted hover:text-fg"
                }`}
              >
                {view === mode && (
                  <motion.span
                    layoutId="tracker-view-pill"
                    transition={{ type: "spring", stiffness: 420, damping: 32, mass: 0.8 }}
                    className="absolute inset-0 rounded bg-hover border border-border -z-10"
                  />
                )}
                {mode === "kanban" ? <Kanban className="w-3.5 h-3.5" /> : <Table className="w-3.5 h-3.5" />}
                {mode}
              </button>
            ))}
          </div>

          <button
            onClick={() => setEmailFormOpen((v) => !v)}
            className="h-7 px-2.5 rounded border border-border bg-surface hover:bg-hover text-xs flex items-center gap-1.5"
          >
            <Mail className="w-3.5 h-3.5" />
            Process Email
          </button>

          <button
            onClick={handleSyncSentinel}
            disabled={syncing}
            className="h-7 px-2.5 rounded bg-blue-600 hover:bg-blue-500 text-white text-xs font-medium flex items-center gap-1.5 disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${syncing ? "animate-spin" : ""}`} />
            Sync Gmail
          </button>
        </div>
      </div>

      {/* Conversion Funnel Metrics */}
      <div className="grid grid-cols-2 sm:grid-cols-6 gap-2.5">
        {[
          ["Discovered", funnel.discovered ?? 0],
          ["Eligible", funnel.eligible ?? 0],
          ["Applied", funnel.applied ?? 0],
          ["OA Assigned", funnel.oa_assigned ?? 0],
          ["Interview", funnel.interview ?? 0],
          ["Offers", funnel.offer ?? 0],
        ].map(([label, val]) => (
          <div key={String(label)} className="rounded-md border border-border bg-surface p-3">
            <div className="text-[11px] text-muted">{label}</div>
            <div className="font-mono text-lg font-semibold tabular-nums mt-0.5">{val}</div>
          </div>
        ))}
      </div>

      {/* Manual / Webhook Recruitment Email Ingestion Form */}
      {emailFormOpen && (
        <form
          onSubmit={handleIngestTestEmail}
          className="rounded-md border border-border bg-surface p-4 space-y-3"
        >
          <div className="text-xs font-semibold">
            Sentinel Email Classifier (Parse & Link Recruitment Email)
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            <input
              required
              value={emailSender}
              onChange={(e) => setEmailSender(e.target.value)}
              placeholder="Sender (e.g. recruiting@stripe.com)"
              className="h-8 px-2.5 rounded border border-border bg-bg text-xs outline-none"
            />
            <input
              required
              value={emailSubject}
              onChange={(e) => setEmailSubject(e.target.value)}
              placeholder="Subject (e.g. Stripe Online Assessment Invite)"
              className="h-8 px-2.5 rounded border border-border bg-bg text-xs outline-none"
            />
          </div>
          <textarea
            required
            rows={2}
            value={emailBody}
            onChange={(e) => setEmailBody(e.target.value)}
            placeholder="Paste recruitment email body (e.g. Please complete your coding test due in 48 hours...)"
            className="w-full p-2.5 rounded border border-border bg-bg text-xs outline-none"
          />
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setEmailFormOpen(false)}
              className="h-7 px-3 rounded border border-border text-xs"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="h-7 px-3 rounded bg-emerald-600 text-white text-xs font-medium"
            >
              Classify & Sync Tracker
            </button>
          </div>
        </form>
      )}

      {view === "kanban" ? (
        <div className="grid grid-cols-1 md:grid-cols-3 xl:grid-cols-6 gap-3">
          {COLUMNS.map((col) => {
            const colItems = apps.filter((a) => a.status === col.status);
            return (
              <div
                key={col.status}
                onDragOver={(e) => e.preventDefault()}
                onDrop={() => {
                  if (draggedId) {
                    handleMoveStatus(draggedId, col.status);
                    setDraggedId(null);
                  }
                }}
                className="rounded-md border border-border bg-surface/60 p-2.5 min-h-[340px] flex flex-col gap-2"
              >
                <div className="flex items-center justify-between px-1 pb-1 border-b border-border">
                  <span className="text-xs font-semibold">{col.label}</span>
                  <span className="font-mono text-[11px] text-muted tabular-nums">
                    {colItems.length}
                  </span>
                </div>

                {colItems.map((app: ApplicationItem) => (
                  <div
                    key={app.id}
                    draggable
                    onDragStart={() => setDraggedId(app.id)}
                    className="rounded border border-border bg-bg p-2.5 space-y-2 cursor-grab active:cursor-grabbing hover:border-muted/60"
                  >
                    <div>
                      <div className="text-xs font-semibold leading-snug">{app.job.title}</div>
                      <div className="text-[11px] text-muted">{app.job.organization}</div>
                    </div>

                    <div className="flex items-center justify-between text-[10px] font-mono text-muted">
                      <span>{app.resume_variant}</span>
                      <span className="text-emerald-400 tabular-nums">
                        {app.job.match_score.toFixed(0)}%
                      </span>
                    </div>

                    {app.email_events?.length > 0 && (
                      <div className="rounded bg-amber-500/10 border border-amber-500/30 px-2 py-1 text-[10px] text-amber-300">
                        {app.email_events[0].summary}
                      </div>
                    )}

                    <div className="flex items-center justify-between pt-1">
                      <button
                        onClick={() =>
                          setPrepTarget({
                            jobId: app.job_id,
                            title: app.job.title,
                            org: app.job.organization,
                          })
                        }
                        className="h-6 px-2 rounded border border-border bg-surface hover:bg-hover text-[11px] flex items-center gap-1"
                      >
                        <BrainCircuit className="w-3 h-3 text-blue-400" />
                        Prep Kit
                      </button>

                      <select
                        value={app.status}
                        onChange={(e) => handleMoveStatus(app.id, e.target.value as ApplicationStatus)}
                        className="h-6 px-1 rounded border border-border bg-surface text-[10px] font-mono"
                      >
                        {COLUMNS.map((c) => (
                          <option key={c.status} value={c.status}>
                            {c.label}
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>
                ))}
              </div>
            );
          })}
        </div>
      ) : (
        <div className="rounded-md border border-border bg-surface overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-border text-muted font-mono text-[11px]">
              <tr>
                <th className="px-4 py-2.5">Role</th>
                <th className="px-4 py-2.5">Organization</th>
                <th className="px-4 py-2.5">Stage</th>
                <th className="px-4 py-2.5">Variant</th>
                <th className="px-4 py-2.5">Latest Email Intel</th>
                <th className="px-4 py-2.5 text-right">Copilot</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {apps.map((app) => (
                <tr key={app.id} className="hover:bg-hover/50">
                  <td className="px-4 py-2.5 font-medium">{app.job.title}</td>
                  <td className="px-4 py-2.5 text-muted">{app.job.organization}</td>
                  <td className="px-4 py-2.5">
                    <select
                      value={app.status}
                      onChange={(e) => handleMoveStatus(app.id, e.target.value as ApplicationStatus)}
                      className="h-7 px-2 rounded border border-border bg-bg font-mono text-[11px]"
                    >
                      {COLUMNS.map((c) => (
                        <option key={c.status} value={c.status}>
                          {c.label}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td className="px-4 py-2.5 font-mono text-[11px]">{app.resume_variant}</td>
                  <td className="px-4 py-2.5 text-muted">
                    {app.email_events?.[0]?.summary || "—"}
                  </td>
                  <td className="px-4 py-2.5 text-right">
                    <button
                      onClick={() =>
                        setPrepTarget({
                          jobId: app.job_id,
                          title: app.job.title,
                          org: app.job.organization,
                        })
                      }
                      className="h-7 px-2.5 rounded border border-border hover:bg-hover text-xs inline-flex items-center gap-1"
                    >
                      <BrainCircuit className="w-3.5 h-3.5 text-blue-400" />
                      Prep Kit
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <PrepKitModal
        jobId={prepTarget?.jobId || null}
        jobTitle={prepTarget?.title || ""}
        organization={prepTarget?.org || ""}
        onClose={() => setPrepTarget(null)}
      />
    </div>
  );
}
