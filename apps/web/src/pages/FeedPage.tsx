import React, { useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { motion } from "framer-motion";
import {
  ArrowUpRight,
  Clock,
  Filter,
  Search,
  Sparkles,
} from "lucide-react";
import { api } from "../lib/api";
import type { JobItem } from "../lib/types";
import { JobIntelligenceDrawer } from "../components/JobIntelligenceDrawer";

const SECTORS = [
  { key: "ALL", label: "All Sectors" },
  { key: "PRIVATE_MNC", label: "Private MNC" },
  { key: "PRIVATE_STARTUP", label: "Startup" },
  { key: "PSU", label: "PSU" },
  { key: "GOVERNMENT", label: "Government" },
  { key: "PUBLIC", label: "Public" },
];

function formatDeadline(iso?: string | null): { text: string; urgent: boolean } {
  if (!iso) return { text: "Rolling", urgent: false };
  const diffDays = Math.ceil((new Date(iso).getTime() - Date.now()) / 86400000);
  if (diffDays < 0) return { text: "Closed", urgent: true };
  if (diffDays <= 7) return { text: `${diffDays}d left`, urgent: true };
  return { text: `${diffDays}d left`, urgent: false };
}

export function FeedPage() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const { jobId } = useParams<{ jobId?: string }>();
  const [sector, setSector] = useState("ALL");
  const [workMode, setWorkMode] = useState("ALL");
  const [minScore, setMinScore] = useState(0);
  const [sortBy, setSortBy] = useState("priority");
  const [search, setSearch] = useState("");
  const [selectedJob, setSelectedJob] = useState<JobItem | null>(null);
  const [cursorIndex, setCursorIndex] = useState(0);

  const { data: jobs = [], isLoading } = useQuery({
    queryKey: ["jobs", sector, workMode, minScore, sortBy, search],
    queryFn: () =>
      api.getJobs({
        sector,
        work_mode: workMode,
        min_score: minScore,
        sort: sortBy,
        search,
      }),
  });

  const { data: prioritized = [] } = useQuery({
    queryKey: ["prioritized-jobs"],
    queryFn: () => api.getPrioritizedJobs(5),
  });

  const safeJobs = useMemo(() => jobs, [jobs]);

  useEffect(() => {
    if (!jobId) return;
    const found = safeJobs.find((j) => j.id === jobId);
    if (found) {
      setSelectedJob(found);
      return;
    }
    api
      .getJob(jobId)
      .then((item) => setSelectedJob(item))
      .catch(() => {});
  }, [jobId, safeJobs]);

  // Keyboard-first J/K list navigation + Enter to open drawer
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (e.key.toLowerCase() === "j") {
        e.preventDefault();
        setCursorIndex((i) => Math.min(Math.max(0, safeJobs.length - 1), i + 1));
      } else if (e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCursorIndex((i) => Math.max(0, i - 1));
      } else if (e.key === "Enter" && safeJobs[cursorIndex]) {
        e.preventDefault();
        setSelectedJob(safeJobs[cursorIndex]);
      } else if (e.key === "Escape") {
        setSelectedJob(null);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [safeJobs, cursorIndex]);

  const handleQuickApply = async (e: React.MouseEvent, job: JobItem) => {
    e.stopPropagation();
    await api.createApplication(job.id, "SAVED");
    qc.invalidateQueries({ queryKey: ["jobs"] });
    const url = new URL(job.apply_url);
    url.searchParams.set("careeros_job_id", job.id);
    window.open(url.toString(), "_blank", "noopener,noreferrer");
  };

  return (
    <div className="space-y-5">
      {/* Header & Top Priority Strip */}
      <div className="flex flex-col md:flex-row md:items-end justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold">Eligible Job Intelligence Feed</h1>
          <p className="text-xs text-muted mt-0.5">
            Rule-verified opportunities ranked by eligibility, hybrid RAG match, and deadline urgency.
            Use <kbd className="font-mono px-1 border border-border rounded">J/K</kbd> &{" "}
            <kbd className="font-mono px-1 border border-border rounded">Enter</kbd> to inspect.
          </p>
        </div>

        <div className="flex items-center gap-2 text-xs font-mono text-muted">
          <span className="px-2 py-1 rounded border border-border bg-surface tabular-nums">
            {safeJobs.length} ELIGIBLE
          </span>
        </div>
      </div>

      {/* Daily High-Leverage Priority Strip */}
      {prioritized.length > 0 && (
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          {prioritized.slice(0, 3).map((job) => {
            const dl = formatDeadline(job.deadline_at);
            return (
              <button
                key={job.id}
                onClick={() => setSelectedJob(job)}
                className="text-left rounded-md border border-border bg-surface hover:bg-hover p-3.5 transition-colors"
              >
                <div className="flex items-center justify-between gap-2 mb-1.5">
                  <span className="font-mono text-[10px] px-1.5 py-0.5 rounded border border-border text-muted">
                    TOP PRIORITY · {job.sector.replace("_", " ")}
                  </span>
                  <span className="font-mono text-xs font-semibold tabular-nums text-emerald-400">
                    {job.match_score.toFixed(0)}%
                  </span>
                </div>
                <div className="text-xs font-semibold truncate">{job.title}</div>
                <div className="text-[11px] text-muted mt-0.5 flex items-center justify-between">
                  <span className="truncate">{job.organization}</span>
                  <span className={`font-mono tabular-nums ${dl.urgent ? "text-amber-400" : ""}`}>
                    {dl.text}
                  </span>
                </div>
              </button>
            );
          })}
        </div>
      )}

      {/* Sector Filter Bar + Multi-facet Controls */}
      <div className="rounded-md border border-border bg-surface p-2.5 flex flex-col lg:flex-row lg:items-center justify-between gap-3">
        <div className="flex items-center gap-1 overflow-x-auto">
          {SECTORS.map((s) => {
            const active = sector === s.key;
            return (
              <button
                key={s.key}
                onClick={() => {
                  setSector(s.key);
                  setCursorIndex(0);
                }}
                className={`relative px-2.5 py-1.5 rounded text-xs font-medium whitespace-nowrap transition-colors ${
                  active ? "text-fg" : "text-muted hover:text-fg"
                }`}
              >
                {active && (
                  <motion.span
                    layoutId="sector-tab-pill"
                    transition={{ type: "spring", stiffness: 420, damping: 32, mass: 0.8 }}
                    className="absolute inset-0 rounded bg-hover border border-border -z-10"
                  />
                )}
                {s.label}
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-muted absolute left-2.5 top-2" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Filter role, org, skill..."
              className="h-7 pl-8 pr-2.5 rounded border border-border bg-bg text-xs outline-none focus:border-blue-500 w-44"
            />
          </div>

          <div className="flex items-center gap-1 text-xs text-muted">
            <Filter className="w-3.5 h-3.5" />
            <select
              value={workMode}
              onChange={(e) => setWorkMode(e.target.value)}
              className="h-7 px-2 rounded border border-border bg-bg text-xs text-fg"
            >
              <option value="ALL">All Modes</option>
              <option value="REMOTE">Remote</option>
              <option value="HYBRID">Hybrid</option>
              <option value="ONSITE">Onsite</option>
            </select>

            <select
              value={minScore}
              onChange={(e) => setMinScore(Number(e.target.value))}
              className="h-7 px-2 rounded border border-border bg-bg text-xs text-fg"
            >
              <option value={0}>Score ≥ 0%</option>
              <option value={60}>Score ≥ 60%</option>
              <option value={75}>Score ≥ 75%</option>
              <option value={85}>Score ≥ 85%</option>
            </select>

            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value)}
              className="h-7 px-2 rounded border border-border bg-bg text-xs text-fg"
            >
              <option value="priority">Sort: Priority</option>
              <option value="match">Sort: Match %</option>
              <option value="deadline">Sort: Deadline</option>
            </select>
          </div>
        </div>
      </div>

      {/* High-Density Job Rows */}
      <div className="rounded-md border border-border bg-surface overflow-hidden divide-y divide-border">
        {isLoading ? (
          Array.from({ length: 6 }).map((_, idx) => (
            <div key={idx} className="px-4 py-3.5 flex items-center justify-between animate-pulse">
              <div className="space-y-2 w-1/2">
                <div className="h-3.5 bg-hover rounded w-2/3" />
                <div className="h-2.5 bg-hover rounded w-1/2" />
              </div>
              <div className="h-6 w-28 bg-hover rounded" />
            </div>
          ))
        ) : safeJobs.length === 0 ? (
          <div className="p-10 text-center text-xs text-muted">
            No eligible jobs match your active filters. Try lowering the minimum match score or switching sector.
          </div>
        ) : (
          safeJobs.map((job, idx) => {
            const dl = formatDeadline(job.deadline_at);
            const activeCursor = idx === cursorIndex;
            return (
              <div
                key={job.id}
                onClick={() => {
                  setCursorIndex(idx);
                  setSelectedJob(job);
                }}
                className={`px-4 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-3 cursor-pointer transition-colors ${
                  activeCursor ? "bg-hover" : "hover:bg-hover/60"
                }`}
              >
                <div className="min-w-0 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-medium truncate">{job.title}</span>
                    <span className="font-mono text-[10px] px-1.5 py-0.5 rounded border border-border text-muted">
                      {job.sector.replace("_", " ")}
                    </span>
                    <span
                      className={`font-mono text-[10px] px-1.5 py-0.5 rounded border ${
                        job.eligibility_status === "ELIGIBLE"
                          ? "border-emerald-500/30 text-emerald-400"
                          : "border-amber-500/30 text-amber-400"
                      }`}
                    >
                      {job.eligibility_status}
                    </span>
                    {job.application_status && (
                      <span className="font-mono text-[10px] px-1.5 py-0.5 rounded border border-blue-500/30 text-blue-400">
                        {job.application_status}
                      </span>
                    )}
                  </div>

                  <div className="text-xs text-muted flex flex-wrap items-center gap-x-3 gap-y-1">
                    <span className="text-fg/90 font-medium">{job.organization}</span>
                    <span>{job.location}</span>
                    <span>{job.work_mode}</span>
                    <span className="font-mono text-[11px]">{job.source_platform}</span>
                    {job.compensation_text && (
                      <span className="font-mono text-[11px] text-fg/80">{job.compensation_text}</span>
                    )}
                  </div>
                </div>

                <div className="flex items-center gap-3 shrink-0">
                  <div className="text-right">
                    <div className="font-mono text-sm font-semibold tabular-nums text-emerald-400">
                      {job.match_score.toFixed(0)}%
                    </div>
                    <div
                      className={`font-mono text-[11px] tabular-nums flex items-center justify-end gap-1 ${
                        dl.urgent ? "text-amber-400" : "text-muted"
                      }`}
                    >
                      <Clock className="w-3 h-3" />
                      {dl.text}
                    </div>
                  </div>

                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      setSelectedJob(job);
                    }}
                    className="h-7 px-2.5 rounded border border-border bg-bg hover:bg-surface text-xs flex items-center gap-1"
                  >
                    <Sparkles className="w-3 h-3 text-blue-400" />
                    Inspect
                  </button>
                  <button
                    onClick={(e) => handleQuickApply(e, job)}
                    className="h-7 px-2.5 rounded bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-medium flex items-center gap-1"
                  >
                    Apply
                    <ArrowUpRight className="w-3 h-3" />
                  </button>
                </div>
              </div>
            );
          })
        )}
      </div>

      <JobIntelligenceDrawer
        job={selectedJob}
        onClose={() => {
          setSelectedJob(null);
          if (jobId) navigate("/", { replace: true });
        }}
        onJobUpdated={(updated) => {
          setSelectedJob(updated);
          qc.invalidateQueries({ queryKey: ["jobs"] });
        }}
        onAppliedOrSaved={() => {
          qc.invalidateQueries({ queryKey: ["jobs"] });
          qc.invalidateQueries({ queryKey: ["applications"] });
        }}
      />
    </div>
  );
}
