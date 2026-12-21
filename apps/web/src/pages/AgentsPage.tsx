import React, { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, FileText, Play, ShieldBan } from "lucide-react";
import { api } from "../lib/api";

export function AgentsPage() {
  const qc = useQueryClient();
  const [discovering, setDiscovering] = useState<string | null>(null);
  const [discoveryMsg, setDiscoveryMsg] = useState<string | null>(null);
  const [lastStats, setLastStats] = useState<any | null>(null);
  const [pdfOrg, setPdfOrg] = useState("ISRO / PSU");
  const [pdfSector, setPdfSector] = useState("PSU");
  const [pdfUrl, setPdfUrl] = useState("https://ncs.gov.in");
  const [pdfParsing, setPdfParsing] = useState(false);
  const [parsedResult, setParsedResult] = useState<any | null>(null);

  const { data: statusData } = useQuery({
    queryKey: ["agents-status"],
    queryFn: api.getAgentsStatus,
  });

  const { data: filteredJobs = [] } = useQuery({
    queryKey: ["filtered-out"],
    queryFn: api.getFilteredOutJobs,
  });

  const handleRunDiscovery = async (
    tier: "all" | "rss" | "search" | "watchlist" = "all",
    sendAlerts = false
  ) => {
    setDiscovering(tier);
    try {
      const res = await api.runDiscoveryNow(true, tier, sendAlerts);
      setDiscoveryMsg(res.summary);
      setLastStats(res.stats || null);
      qc.invalidateQueries({ queryKey: ["agents-status"] });
      qc.invalidateQueries({ queryKey: ["filtered-out"] });
      qc.invalidateQueries({ queryKey: ["jobs"] });
      qc.invalidateQueries({ queryKey: ["notification-history"] });
    } finally {
      setDiscovering(null);
    }
  };

  const handleParsePdf = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setPdfParsing(true);
    try {
      const res = await api.parseGovtPdf(file, pdfOrg, pdfSector, pdfUrl);
      setParsedResult(res);
      qc.invalidateQueries({ queryKey: ["jobs"] });
      qc.invalidateQueries({ queryKey: ["filtered-out"] });
    } finally {
      setPdfParsing(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold">Autonomous Agents &amp; 4-Layer Discovery</h1>
          <p className="text-xs text-muted mt-0.5">
            RSS Radar, Tavily Live Search, Hash-Monitored Watchlist, PyMuPDF Parser, and Filtered-Out transparency.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => handleRunDiscovery("rss", false)}
            disabled={Boolean(discovering)}
            className="h-8 px-3 rounded border border-border bg-surface hover:bg-hover text-xs font-medium disabled:opacity-50"
          >
            {discovering === "rss" ? "Syncing RSS..." : "Sync RSS Radar"}
          </button>
          <button
            onClick={() => handleRunDiscovery("search", false)}
            disabled={Boolean(discovering)}
            className="h-8 px-3 rounded border border-border bg-surface hover:bg-hover text-xs font-medium disabled:opacity-50"
          >
            {discovering === "search" ? "Searching..." : "Run Live Web Search"}
          </button>
          <button
            onClick={() => handleRunDiscovery("watchlist", false)}
            disabled={Boolean(discovering)}
            className="h-8 px-3 rounded border border-border bg-surface hover:bg-hover text-xs font-medium disabled:opacity-50"
          >
            {discovering === "watchlist" ? "Checking..." : "Check Official Watchlist"}
          </button>
          <button
            onClick={() => handleRunDiscovery("all", true)}
            disabled={Boolean(discovering)}
            className="h-8 px-3.5 rounded bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-medium flex items-center gap-1.5 disabled:opacity-50"
          >
            <Play className="w-3.5 h-3.5" />
            {discovering === "all" ? "Running Full Discovery..." : "Run Full Discovery + Send Alerts"}
          </button>
        </div>
      </div>

      {discoveryMsg && (
        <div className="rounded-md border border-emerald-500/30 bg-emerald-500/5 px-4 py-3 space-y-2">
          <div className="text-xs text-emerald-400 font-mono">{discoveryMsg}</div>
          {lastStats && (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
              <div className="rounded border border-border bg-bg px-2.5 py-1.5">
                <div className="text-[10px] text-muted">DISCOVERED</div>
                <div className="font-mono font-semibold tabular-nums">{lastStats.total_scanned ?? 0}</div>
              </div>
              <div className="rounded border border-border bg-bg px-2.5 py-1.5">
                <div className="text-[10px] text-muted">NEW ELIGIBLE</div>
                <div className="font-mono font-semibold text-emerald-400 tabular-nums">
                  {lastStats.eligible_new ?? 0}
                </div>
              </div>
              <div className="rounded border border-border bg-bg px-2.5 py-1.5">
                <div className="text-[10px] text-muted">NEEDS VERIFICATION</div>
                <div className="font-mono font-semibold text-amber-400 tabular-nums">
                  {lastStats.needs_verification_new ?? 0}
                </div>
              </div>
              <div className="rounded border border-border bg-bg px-2.5 py-1.5">
                <div className="text-[10px] text-muted">EMAILED</div>
                <div className="font-mono font-semibold text-blue-400 tabular-nums">
                  {lastStats.emailed ?? 0}
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Worker Health Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        {(statusData?.workers || []).map((w: any) => (
          <div key={w.name} className="rounded-md border border-border bg-surface p-3.5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold flex items-center gap-1.5">
                <Activity className="w-3.5 h-3.5 text-emerald-500" />
                {w.name}
              </span>
              <span className="font-mono text-[10px] px-1.5 py-0.5 rounded border border-emerald-500/30 text-emerald-400">
                {w.status}
              </span>
            </div>
            <div className="text-[11px] text-muted font-mono mt-1.5">{w.schedule}</div>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {/* Govt / PSU PDF Notification Parser */}
        <section className="rounded-md border border-border bg-surface p-4 space-y-3">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-muted flex items-center gap-1.5">
            <FileText className="w-3.5 h-3.5" />
            Govt / PSU Official Notification PDF Parser (PyMuPDF)
          </h2>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 text-xs">
            <input
              value={pdfOrg}
              onChange={(e) => setPdfOrg(e.target.value)}
              placeholder="Organization"
              className="h-8 px-2.5 rounded border border-border bg-bg outline-none"
            />
            <select
              value={pdfSector}
              onChange={(e) => setPdfSector(e.target.value)}
              className="h-8 px-2.5 rounded border border-border bg-bg"
            >
              <option value="PSU">PSU</option>
              <option value="GOVERNMENT">GOVERNMENT</option>
              <option value="PUBLIC">PUBLIC</option>
            </select>
            <input
              value={pdfUrl}
              onChange={(e) => setPdfUrl(e.target.value)}
              placeholder="Apply URL"
              className="h-8 px-2.5 rounded border border-border bg-bg outline-none"
            />
          </div>

          <label className="flex items-center justify-center h-16 rounded border border-dashed border-border bg-bg hover:bg-hover cursor-pointer text-xs text-muted">
            {pdfParsing ? "Extracting structured notification JSON..." : "Upload Recruitment Notification PDF"}
            <input type="file" accept=".pdf" onChange={handleParsePdf} className="hidden" />
          </label>

          {parsedResult && (
            <pre className="rounded border border-border bg-bg p-3 text-[11px] font-mono overflow-x-auto max-h-56">
              {JSON.stringify(parsedResult.parsed, null, 2)}
            </pre>
          )}
        </section>

        {/* Recent Agent Runs */}
        <section className="rounded-md border border-border bg-surface p-4 space-y-3">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-muted">
            Recent Worker Execution Logs
          </h2>
          <div className="space-y-2 max-h-72 overflow-y-auto">
            {(statusData?.recent_runs || []).map((run: any) => (
              <div key={run.id} className="rounded border border-border bg-bg p-2.5 text-xs">
                <div className="flex items-center justify-between font-mono text-[11px]">
                  <span className="font-semibold">{run.agent_name}</span>
                  <span className="text-emerald-400">{run.status}</span>
                </div>
                <div className="text-muted mt-1">{run.summary}</div>
              </div>
            ))}
          </div>
        </section>
      </div>

      {/* Filtered Out Audit Log */}
      <section className="rounded-md border border-border bg-surface overflow-hidden">
        <div className="px-4 py-3 border-b border-border flex items-center justify-between">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-muted flex items-center gap-1.5">
            <ShieldBan className="w-3.5 h-3.5 text-red-400" />
            Gatekeeper Filtered-Out Audit Log ({filteredJobs.length})
          </h2>
          <span className="text-[11px] text-muted">
            Automatically blocked before reaching main feed
          </span>
        </div>

        <div className="divide-y divide-border">
          {filteredJobs.map((job) => (
            <div key={job.id} className="p-4 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <span className="text-xs font-semibold">{job.title}</span>
                  <span className="text-xs text-muted ml-2">· {job.organization}</span>
                </div>
                <span className="font-mono text-[10px] px-2 py-0.5 rounded border border-red-500/40 text-red-400">
                  NOT_ELIGIBLE
                </span>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-1.5 text-[11px]">
                {job.eligibility_reasoning
                  .filter((r) => r.passed === false)
                  .map((r, idx) => (
                    <div
                      key={idx}
                      className="rounded border border-red-500/20 bg-red-500/5 px-2.5 py-1.5 text-red-300"
                    >
                      <strong>{r.criterion}:</strong> {r.detail}
                    </div>
                  ))}
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
