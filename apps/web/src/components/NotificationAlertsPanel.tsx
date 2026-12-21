import React, { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, Mail, RefreshCw, Send } from "lucide-react";
import { api } from "../lib/api";
import type { Sector } from "../lib/types";

const SECTOR_OPTIONS: Array<{ key: Sector; label: string }> = [
  { key: "GOVERNMENT", label: "Government" },
  { key: "PSU", label: "PSU" },
  { key: "PUBLIC", label: "Public" },
  { key: "PRIVATE_MNC", label: "Private MNC" },
  { key: "PRIVATE_STARTUP", label: "Startup" },
];

interface Props {
  gmailAuth: any;
}

export function NotificationAlertsPanel({ gmailAuth }: Props) {
  const qc = useQueryClient();
  const { data: prefs } = useQuery({
    queryKey: ["notification-preferences"],
    queryFn: api.getNotificationPreferences,
  });
  const { data: history = [] } = useQuery({
    queryKey: ["notification-history"],
    queryFn: api.getNotificationHistory,
  });

  const [enabled, setEnabled] = useState(true);
  const [sectors, setSectors] = useState<Sector[]>(["GOVERNMENT", "PSU", "PUBLIC"]);
  const [includeLikely, setIncludeLikely] = useState(false);
  const [minScore, setMinScore] = useState(60);
  const [cadence, setCadence] = useState<"INSTANT" | "DAILY_DIGEST" | "WEEKLY_DIGEST">("INSTANT");
  const [remind3d, setRemind3d] = useState(true);
  const [remind1d, setRemind1d] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<any | null>(null);

  useEffect(() => {
    if (!prefs) return;
    setEnabled(prefs.email_alerts_enabled);
    setSectors(prefs.alert_sectors || ["GOVERNMENT", "PSU", "PUBLIC"]);
    setIncludeLikely(prefs.include_likely_eligible);
    setMinScore(prefs.min_match_score ?? 60);
    setCadence(prefs.cadence || "INSTANT");
    const days = prefs.deadline_reminder_days || [3, 1];
    setRemind3d(days.includes(3));
    setRemind1d(days.includes(1));
  }, [prefs]);

  const toggleSector = (sec: Sector) => {
    setSectors((prev) => (prev.includes(sec) ? prev.filter((s) => s !== sec) : [...prev, sec]));
  };

  const handleSavePrefs = async () => {
    setSaving(true);
    try {
      const days: number[] = [];
      if (remind3d) days.push(3);
      if (remind1d) days.push(1);
      await api.updateNotificationPreferences({
        email_alerts_enabled: enabled,
        alert_sectors: sectors,
        include_likely_eligible: includeLikely,
        min_match_score: minScore,
        cadence,
        deadline_reminder_days: days,
      });
      qc.invalidateQueries({ queryKey: ["notification-preferences"] });
    } finally {
      setSaving(false);
    }
  };

  const handleSendTest = async () => {
    setTesting(true);
    setTestResult(null);
    try {
      const res = await api.sendTestNotification();
      setTestResult(res);
      qc.invalidateQueries({ queryKey: ["notification-history"] });
    } catch (err: any) {
      setTestResult({ ok: false, error: err?.message || "Failed to send test alert" });
    } finally {
      setTesting(false);
    }
  };

  const gmailStatus = gmailAuth?.status || "DISCONNECTED";
  const hasSendScope = Boolean(gmailAuth?.has_send_scope);
  const smtpActive = Boolean(gmailAuth?.smtp_fallback_configured || gmailAuth?.resend_fallback_configured);

  let transportBadgeText = "Disconnected";
  let transportBadgeClass = "border-border text-muted";
  if (gmailStatus === "CONNECTED" && hasSendScope) {
    transportBadgeText = "Connected with Send Scope";
    transportBadgeClass = "border-emerald-500/40 text-emerald-400";
  } else if (gmailStatus === "NEEDS_REAUTH") {
    transportBadgeText = "Needs Re-auth";
    transportBadgeClass = "border-amber-500/40 text-amber-400";
  } else if (smtpActive) {
    transportBadgeText = "SMTP Fallback Active";
    transportBadgeClass = "border-blue-500/40 text-blue-400";
  } else if (gmailStatus === "CONNECTED") {
    transportBadgeText = "Read-Only Only (Reconnect)";
    transportBadgeClass = "border-amber-500/40 text-amber-400";
  }

  return (
    <section className="rounded-md border border-border bg-surface p-4 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-xs font-semibold uppercase tracking-wider text-muted flex items-center gap-1.5">
            <Bell className="w-3.5 h-3.5 text-emerald-500" />
            Notifications &amp; Gmail Alerts
          </h2>
          <p className="text-[11px] text-muted mt-0.5">
            Locked recipient: <span className="font-mono text-fg">{prefs?.recipient_email || "..."}</span>
          </p>
        </div>

        <span className={`font-mono text-[11px] px-2 py-0.5 rounded border ${transportBadgeClass}`}>
          {transportBadgeText}
        </span>
      </div>

      {(gmailStatus === "NEEDS_REAUTH" || (gmailStatus === "CONNECTED" && !hasSendScope)) &&
        gmailAuth?.auth_url && (
          <div className="rounded border border-amber-500/40 bg-amber-500/10 p-3 flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="text-amber-300">
              {gmailStatus === "NEEDS_REAUTH"
                ? "Gmail OAuth token expired or was revoked. Reconnect to restore primary Gmail delivery."
                : "Current Gmail connection has read-only scope only. Reconnect once to grant gmail.send alerts."}
            </span>
            <a
              href={gmailAuth.auth_url}
              className="h-7 px-3 leading-7 rounded bg-amber-600 hover:bg-amber-500 text-white text-xs font-medium flex items-center gap-1.5"
            >
              <RefreshCw className="w-3 h-3" />
              Reconnect Gmail (Enable Alerts)
            </a>
          </div>
        )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
        <div className="space-y-3">
          <label className="flex items-center justify-between rounded border border-border bg-bg px-3 py-2 cursor-pointer">
            <span>Enable Automated Eligible Job Alerts</span>
            <input
              type="checkbox"
              checked={enabled}
              onChange={(e) => setEnabled(e.target.checked)}
              className="accent-emerald-500"
            />
          </label>

          <div>
            <div className="text-[11px] text-muted mb-1.5">Alert Sectors</div>
            <div className="flex flex-wrap gap-1.5">
              {SECTOR_OPTIONS.map((sec) => {
                const active = sectors.includes(sec.key);
                return (
                  <button
                    key={sec.key}
                    type="button"
                    onClick={() => toggleSector(sec.key)}
                    className={`px-2 py-1 rounded border font-mono text-[11px] transition-colors ${
                      active
                        ? "border-emerald-500/50 bg-emerald-500/10 text-emerald-400"
                        : "border-border bg-bg text-muted"
                    }`}
                  >
                    {sec.label}
                  </button>
                );
              })}
            </div>
          </div>

          <label className="flex items-center gap-2 text-[11px] text-muted cursor-pointer">
            <input
              type="checkbox"
              checked={includeLikely}
              onChange={(e) => setIncludeLikely(e.target.checked)}
              className="accent-emerald-500"
            />
            <span>Include LIKELY_ELIGIBLE openings (not only confirmed ELIGIBLE)</span>
          </label>
        </div>

        <div className="space-y-3">
          <label className="block space-y-1">
            <span className="text-[11px] text-muted">Cadence</span>
            <select
              value={cadence}
              onChange={(e) => setCadence(e.target.value as any)}
              className="w-full h-8 px-2.5 rounded border border-border bg-bg text-xs"
            >
              <option value="INSTANT">Instant Batched (Post-Sync)</option>
              <option value="DAILY_DIGEST">Daily Digest (09:00 IST)</option>
              <option value="WEEKLY_DIGEST">Weekly Digest (Mon 09:00 IST)</option>
            </select>
          </label>

          <label className="block space-y-1">
            <div className="flex justify-between text-[11px] text-muted">
              <span>Minimum Match Score</span>
              <span className="font-mono text-fg tabular-nums">{minScore}%</span>
            </div>
            <input
              type="range"
              min={0}
              max={95}
              step={5}
              value={minScore}
              onChange={(e) => setMinScore(Number(e.target.value))}
              className="w-full accent-emerald-500"
            />
          </label>

          <div className="flex items-center gap-4 text-[11px] text-muted">
            <span>Deadline Reminders:</span>
            <label className="flex items-center gap-1 cursor-pointer">
              <input
                type="checkbox"
                checked={remind3d}
                onChange={(e) => setRemind3d(e.target.checked)}
                className="accent-emerald-500"
              />
              <span>3 Days</span>
            </label>
            <label className="flex items-center gap-1 cursor-pointer">
              <input
                type="checkbox"
                checked={remind1d}
                onChange={(e) => setRemind1d(e.target.checked)}
                className="accent-emerald-500"
              />
              <span>1 Day</span>
            </label>
          </div>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2 pt-1">
        <button
          type="button"
          onClick={handleSavePrefs}
          disabled={saving}
          className="h-8 px-3.5 rounded bg-blue-600 hover:bg-blue-500 text-white text-xs font-medium disabled:opacity-50"
        >
          {saving ? "Saving..." : "Save Alert Preferences"}
        </button>

        <button
          type="button"
          onClick={handleSendTest}
          disabled={testing}
          className="h-8 px-3.5 rounded border border-emerald-500/40 bg-emerald-500/10 hover:bg-emerald-500/20 text-emerald-400 text-xs font-medium flex items-center gap-1.5 disabled:opacity-50"
        >
          <Send className="w-3.5 h-3.5" />
          {testing ? "Sending..." : "Send Test Govt/PSU Alert"}
        </button>
      </div>

      {testResult && (
        <div
          className={`rounded border px-3 py-2 text-xs ${
            testResult.ok
              ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-400"
              : "border-red-500/40 bg-red-500/10 text-red-400"
          }`}
        >
          {testResult.ok
            ? `Test alert delivered to ${testResult.recipient_email} via ${testResult.provider_used} (${testResult.jobs_included} job cards).`
            : `Delivery failed (${testResult.provider_used || "none"}): ${testResult.error}`}
        </div>
      )}

      {/* Delivery History Table */}
      <div className="pt-2 border-t border-border space-y-2">
        <div className="text-[11px] font-semibold uppercase tracking-wider text-muted flex items-center gap-1.5">
          <Mail className="w-3 h-3" /> Delivery History ({history.length})
        </div>
        {history.length === 0 ? (
          <div className="text-[11px] text-muted">
            No alerts sent yet. New eligible Govt/PSU discoveries matching your criteria will log here.
          </div>
        ) : (
          <div className="overflow-x-auto max-h-48 overflow-y-auto rounded border border-border bg-bg">
            <table className="w-full text-left text-[11px]">
              <thead className="border-b border-border text-muted font-mono">
                <tr>
                  <th className="p-2">Job</th>
                  <th className="p-2">Type</th>
                  <th className="p-2">Provider</th>
                  <th className="p-2">Status</th>
                  <th className="p-2">Sent</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {history.slice(0, 15).map((row) => (
                  <tr key={row.id}>
                    <td className="p-2 truncate max-w-[180px]">
                      {row.organization ? `${row.organization} — ` : ""}
                      {row.job_title || row.job_id.slice(0, 8)}
                    </td>
                    <td className="p-2 font-mono">{row.alert_type}</td>
                    <td className="p-2 font-mono">{row.provider_used}</td>
                    <td className="p-2 font-mono">
                      <span className={row.status === "SENT" ? "text-emerald-400" : "text-red-400"}>
                        {row.status}
                      </span>
                      {row.error_message && (
                        <div className="text-[10px] text-red-300 truncate max-w-[180px]">
                          {row.error_message}
                        </div>
                      )}
                    </td>
                    <td className="p-2 font-mono text-muted">
                      {new Date(row.sent_at).toLocaleString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  );
}
