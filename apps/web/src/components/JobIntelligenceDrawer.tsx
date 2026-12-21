import React, { useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  AlertCircle,
  CheckCircle2,
  Copy,
  Download,
  ExternalLink,
  FileText,
  Sparkles,
  X,
  XCircle,
} from "lucide-react";
import { API_ORIGIN, api } from "../lib/api";
import type { JobItem } from "../lib/types";

interface Props {
  job: JobItem | null;
  onClose: () => void;
  onAppliedOrSaved: () => void;
  onJobUpdated?: (updated: JobItem) => void;
}

export function JobIntelligenceDrawer({ job, onClose, onAppliedOrSaved, onJobUpdated }: Props) {
  const [tab, setTab] = useState<"overview" | "tailor">("overview");
  const [tailoring, setTailoring] = useState(false);
  const [deepScanning, setDeepScanning] = useState(false);
  const [deepScanError, setDeepScanError] = useState<string | null>(null);
  const [tailoredPack, setTailoredPack] = useState<any | null>(null);
  const [selectedVariant, setSelectedVariant] = useState<string>("");
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  if (!job) return null;

  const details = job.structured_details || {};
  const selectionSteps: string[] = details.selection_process || [];
  const hasPdfTarget = Boolean(
    job.official_pdf_url || String(job.apply_url || "").toLowerCase().endsWith(".pdf")
  );

  const handleDeepScanPdf = async () => {
    setDeepScanning(true);
    setDeepScanError(null);
    try {
      const updated = await api.deepScanJobPdf(job.id);
      onJobUpdated?.(updated);
    } catch (err: any) {
      setDeepScanError(err?.message || "Deep-scan PDF failed");
    } finally {
      setDeepScanning(false);
    }
  };

  const handleTailor = async () => {
    setTailoring(true);
    try {
      const pack = await api.tailorApplication(job.id, selectedVariant || undefined);
      setTailoredPack(pack);
      setTab("tailor");
      onAppliedOrSaved();
    } finally {
      setTailoring(false);
    }
  };

  const handleOneClickApply = async () => {
    await api.createApplication(job.id, "SAVED");
    onAppliedOrSaved();
    const url = new URL(job.apply_url);
    url.searchParams.set("careeros_job_id", job.id);
    window.open(url.toString(), "_blank", "noopener,noreferrer");
  };

  const copyText = (key: string, text: string) => {
    navigator.clipboard.writeText(text);
    setCopiedKey(key);
    setTimeout(() => setCopiedKey(null), 1500);
  };

  return (
    <AnimatePresence>
      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        className="fixed inset-0 z-40 bg-black/50 flex justify-end"
        onClick={onClose}
      >
        <motion.aside
          initial={{ x: "100%" }}
          animate={{ x: 0 }}
          exit={{ x: "100%" }}
          transition={{ type: "spring", stiffness: 420, damping: 32, mass: 0.8 }}
          onClick={(e) => e.stopPropagation()}
          className="w-full max-w-2xl bg-bg border-l border-border h-full flex flex-col overflow-hidden"
        >
          {/* Header */}
          <div className="px-5 py-4 border-b border-border bg-surface flex items-start justify-between gap-4">
            <div className="min-w-0">
              <div className="flex items-center gap-2 mb-1">
                <span className="font-mono text-[11px] px-1.5 py-0.5 rounded border border-border text-muted">
                  {job.sector.replace("_", " ")}
                </span>
                <span className="font-mono text-[11px] text-muted">{job.source_platform}</span>
                <span className="font-mono text-[11px] tabular-nums px-1.5 py-0.5 rounded border border-emerald-500/30 text-emerald-400">
                  {job.match_score.toFixed(0)}% MATCH
                </span>
              </div>
              <h2 className="text-base font-semibold truncate">{job.title}</h2>
              <p className="text-xs text-muted mt-0.5">
                {job.organization} · {job.location} · {job.work_mode}
                {job.compensation_text ? ` · ${job.compensation_text}` : ""}
              </p>
            </div>

            <button
              onClick={onClose}
              className="h-7 w-7 rounded border border-border hover:bg-hover flex items-center justify-center text-muted hover:text-fg"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          {/* Tabs + Primary Actions */}
          <div className="px-5 py-2.5 border-b border-border flex flex-wrap items-center justify-between gap-2 bg-surface/50">
            <div className="flex items-center gap-1">
              {(["overview", "tailor"] as const).map((t) => (
                <button
                  key={t}
                  onClick={() => setTab(t)}
                  className={`relative px-3 py-1 rounded text-xs font-medium capitalize ${
                    tab === t ? "text-fg" : "text-muted hover:text-fg"
                  }`}
                >
                  {tab === t && (
                    <motion.span
                      layoutId="drawer-tab-pill"
                      transition={{ type: "spring", stiffness: 420, damping: 32, mass: 0.8 }}
                      className="absolute inset-0 rounded bg-hover border border-border -z-10"
                    />
                  )}
                  {t === "overview" ? "Intelligence & Eligibility" : "Application Studio"}
                </button>
              ))}
            </div>

            <div className="flex items-center gap-2">
              <button
                onClick={handleTailor}
                disabled={tailoring}
                className="h-7 px-3 rounded border border-border bg-surface hover:bg-hover text-xs font-medium flex items-center gap-1.5 disabled:opacity-50"
              >
                <Sparkles className="w-3.5 h-3.5 text-blue-400" />
                {tailoring ? "Tailoring..." : "Tailor Pack"}
              </button>
              <button
                onClick={handleOneClickApply}
                className="h-7 px-3 rounded bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-medium flex items-center gap-1.5"
              >
                <ExternalLink className="w-3.5 h-3.5" />
                1-Click Apply
              </button>
            </div>
          </div>

          {/* Body */}
          <div className="flex-1 overflow-y-auto p-5 space-y-5">
            {tab === "overview" ? (
              <>
                {/* Eligibility Checklist */}
                <section className="rounded-md border border-border bg-surface p-4">
                  <div className="flex items-center justify-between mb-3">
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-muted">
                      Evidence-Backed Eligibility
                    </h3>
                    <span
                      className={`font-mono text-[11px] px-2 py-0.5 rounded border ${
                        job.eligibility_status === "ELIGIBLE"
                          ? "border-emerald-500/40 text-emerald-400"
                          : job.eligibility_status === "NOT_ELIGIBLE"
                          ? "border-red-500/40 text-red-400"
                          : "border-amber-500/40 text-amber-400"
                      }`}
                    >
                      {job.eligibility_status}
                    </span>
                  </div>
                  <ul className="space-y-2">
                    {job.eligibility_reasoning.map((ev, i) => (
                      <li key={i} className="flex items-start gap-2.5 text-xs">
                        {ev.passed === true ? (
                          <CheckCircle2 className="w-4 h-4 text-emerald-500 shrink-0 mt-0.5" />
                        ) : ev.passed === false ? (
                          <XCircle className="w-4 h-4 text-red-500 shrink-0 mt-0.5" />
                        ) : (
                          <AlertCircle className="w-4 h-4 text-amber-500 shrink-0 mt-0.5" />
                        )}
                        <div>
                          <span className="font-medium">{ev.criterion}: </span>
                          <span className="text-muted">{ev.detail}</span>
                        </div>
                      </li>
                    ))}
                  </ul>
                </section>

                {/* Weighted Match Breakdown */}
                <section className="rounded-md border border-border bg-surface p-4">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-muted mb-3">
                    Weighted RAG Match Breakdown
                  </h3>
                  <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
                    {[
                      ["Skills", job.score_breakdown?.skills ?? 0, 40],
                      ["Projects", job.score_breakdown?.projects ?? 0, 25],
                      ["Education", job.score_breakdown?.education ?? 0, 15],
                      ["Role Fit", job.score_breakdown?.role_fit ?? 0, 12],
                      ["Location", job.score_breakdown?.location_mode ?? 0, 8],
                    ].map(([label, val, max]) => (
                      <div key={String(label)} className="rounded border border-border bg-bg p-2.5">
                        <div className="text-[11px] text-muted">{label}</div>
                        <div className="font-mono text-sm font-semibold tabular-nums mt-0.5">
                          {val}
                          <span className="text-muted text-[11px]">/{max}</span>
                        </div>
                      </div>
                    ))}
                  </div>
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    {job.matched_skills.map((sk) => (
                      <span
                        key={sk}
                        className="font-mono text-[11px] px-2 py-0.5 rounded border border-emerald-500/30 text-emerald-400"
                      >
                        + {sk}
                      </span>
                    ))}
                    {job.missing_skills.map((sk) => (
                      <span
                        key={sk}
                        className="font-mono text-[11px] px-2 py-0.5 rounded border border-amber-500/30 text-amber-400"
                      >
                        gap: {sk}
                      </span>
                    ))}
                  </div>
                </section>

                {/* Govt/PSU Official Notification Metadata */}
                {(details.advertisement_no ||
                  job.official_pdf_url ||
                  job.eligibility_status === "NEEDS_VERIFICATION" ||
                  details.pdf_needs_deep_scan) && (
                  <section className="rounded-md border border-border bg-surface p-4 space-y-2.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h3 className="text-xs font-semibold uppercase tracking-wider text-muted">
                        Official Govt / PSU Notification
                      </h3>
                      <div className="flex items-center gap-2">
                        {hasPdfTarget && (
                          <button
                            type="button"
                            onClick={handleDeepScanPdf}
                            disabled={deepScanning}
                            className="h-6 px-2.5 rounded border border-amber-500/40 bg-amber-500/10 hover:bg-amber-500/20 text-amber-400 text-[11px] font-medium disabled:opacity-50"
                          >
                            {deepScanning ? "Scanning PDF..." : "Deep-Scan Official PDF"}
                          </button>
                        )}
                        {job.official_pdf_url && (
                          <a
                            href={job.official_pdf_url}
                            target="_blank"
                            rel="noreferrer"
                            className="text-xs text-blue-400 hover:underline flex items-center gap-1"
                          >
                            <FileText className="w-3.5 h-3.5" /> Official PDF
                          </a>
                        )}
                      </div>
                    </div>
                    {deepScanError && (
                      <div className="text-[11px] text-red-400">{deepScanError}</div>
                    )}
                    <div className="grid grid-cols-2 gap-2 text-xs">
                      {details.advertisement_no && (
                        <div>
                          <span className="text-muted">Advt No: </span>
                          <span className="font-mono">{details.advertisement_no}</span>
                        </div>
                      )}
                      {details.vacancies_total && (
                        <div>
                          <span className="text-muted">Total Vacancies: </span>
                          <span className="font-mono">{details.vacancies_total}</span>
                        </div>
                      )}
                      {(details.pay_scale || details.pay_level) && (
                        <div>
                          <span className="text-muted">Pay Scale: </span>
                          <span className="font-mono">{details.pay_scale || details.pay_level}</span>
                        </div>
                      )}
                      {details.age_limit && (
                        <div>
                          <span className="text-muted">Base Age Limit: </span>
                          <span className="font-mono">{details.age_limit} yrs</span>
                        </div>
                      )}
                      {details.application_fee && (
                        <div>
                          <span className="text-muted">Fee: </span>
                          <span className="font-mono">{details.application_fee}</span>
                        </div>
                      )}
                      {details.opening_date && (
                        <div>
                          <span className="text-muted">Opening Date: </span>
                          <span className="font-mono">{details.opening_date}</span>
                        </div>
                      )}
                      {details.closing_date && (
                        <div>
                          <span className="text-muted">Closing Date: </span>
                          <span className="font-mono">{details.closing_date}</span>
                        </div>
                      )}
                    </div>
                    {details.qualification && (
                      <div className="text-[11px] text-muted pt-1 border-t border-border">
                        <strong className="text-fg">Qualification: </strong>
                        {details.qualification}
                      </div>
                    )}
                  </section>
                )}

                {/* Selection Process Timeline */}
                {selectionSteps.length > 0 && (
                  <section className="rounded-md border border-border bg-surface p-4">
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-muted mb-2.5">
                      Selection Process
                    </h3>
                    <div className="flex flex-wrap items-center gap-2">
                      {selectionSteps.map((step, idx) => (
                        <React.Fragment key={step}>
                          <span className="text-xs px-2.5 py-1 rounded border border-border bg-bg font-medium">
                            {idx + 1}. {step}
                          </span>
                          {idx < selectionSteps.length - 1 && (
                            <span className="text-muted text-xs">→</span>
                          )}
                        </React.Fragment>
                      ))}
                    </div>
                  </section>
                )}

                {/* Full Description */}
                <section className="rounded-md border border-border bg-surface p-4">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-muted mb-2">
                    Job Description (Sanitized)
                  </h3>
                  <pre className="whitespace-pre-wrap font-sans text-xs text-muted leading-relaxed">
                    {job.description_raw}
                  </pre>
                </section>
              </>
            ) : (
              <div className="space-y-4">
                <div className="rounded-md border border-border bg-surface p-4 flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <div className="text-xs font-medium">Resume Variant Selector</div>
                    <div className="text-[11px] text-muted">
                      Grounded strictly in verified Profile Vault chunks (zero fabrication)
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <select
                      value={selectedVariant}
                      onChange={(e) => setSelectedVariant(e.target.value)}
                      className="h-8 px-2.5 rounded border border-border bg-bg text-xs"
                    >
                      <option value="">Auto-Select Optimal Variant</option>
                      <option value="software_ai">Software & AI Systems</option>
                      <option value="fullstack">Full-Stack Product</option>
                      <option value="core_embedded">Core Electronics & Embedded</option>
                      <option value="govt_psu">Govt & PSU Engineering</option>
                    </select>
                    <button
                      onClick={handleTailor}
                      disabled={tailoring}
                      className="h-8 px-3 rounded bg-blue-600 hover:bg-blue-500 text-white text-xs font-medium"
                    >
                      {tailoring ? "Generating..." : "Generate ATS Pack"}
                    </button>
                  </div>
                </div>

                {tailoredPack ? (
                  <>
                    <div className="rounded-md border border-border bg-surface p-4 flex items-center justify-between">
                      <div>
                        <div className="text-xs font-semibold">
                          Tailored ATS Resume ({tailoredPack.resume_variant})
                        </div>
                        <div className="text-[11px] text-muted mt-0.5">
                          {tailoredPack.tailored_summary}
                        </div>
                      </div>
                      <div className="flex items-center gap-2 shrink-0">
                        <a
                          href={`${API_ORIGIN}${tailoredPack.tailored_resume_url}`}
                          target="_blank"
                          rel="noreferrer"
                          className="h-7 px-2.5 rounded border border-border hover:bg-hover text-xs flex items-center gap-1"
                        >
                          <Download className="w-3.5 h-3.5" /> PDF
                        </a>
                        <a
                          href={`${API_ORIGIN}${tailoredPack.tailored_docx_url}`}
                          target="_blank"
                          rel="noreferrer"
                          className="h-7 px-2.5 rounded border border-border hover:bg-hover text-xs flex items-center gap-1"
                        >
                          <Download className="w-3.5 h-3.5" /> DOCX
                        </a>
                      </div>
                    </div>

                    <div className="rounded-md border border-border bg-surface p-4">
                      <div className="flex items-center justify-between mb-2">
                        <span className="text-xs font-semibold">3-Sentence Referral / Cold Outreach</span>
                        <button
                          onClick={() => copyText("outreach", tailoredPack.outreach_note)}
                          className="text-xs text-muted hover:text-fg flex items-center gap-1"
                        >
                          <Copy className="w-3 h-3" />
                          {copiedKey === "outreach" ? "Copied" : "Copy"}
                        </button>
                      </div>
                      <p className="text-xs text-muted leading-relaxed">{tailoredPack.outreach_note}</p>
                    </div>

                    <div className="rounded-md border border-border bg-surface p-4">
                      <div className="flex items-center justify-between mb-2">
                        <span className="text-xs font-semibold">Tailored Cover Letter</span>
                        <button
                          onClick={() => copyText("cover", tailoredPack.cover_letter_text)}
                          className="text-xs text-muted hover:text-fg flex items-center gap-1"
                        >
                          <Copy className="w-3 h-3" />
                          {copiedKey === "cover" ? "Copied" : "Copy"}
                        </button>
                      </div>
                      <pre className="whitespace-pre-wrap font-sans text-xs text-muted leading-relaxed">
                        {tailoredPack.cover_letter_text}
                      </pre>
                    </div>

                    <div className="rounded-md border border-border bg-surface p-4 space-y-2.5">
                      <div className="text-xs font-semibold">Screening Q&A Bank</div>
                      {(tailoredPack.screening_answers || []).map((qa: any, idx: number) => (
                        <div key={idx} className="rounded border border-border bg-bg p-2.5 text-xs">
                          <div className="font-medium">{qa.question}</div>
                          <div className="text-muted mt-1">{qa.answer}</div>
                        </div>
                      ))}
                    </div>
                  </>
                ) : (
                  <div className="rounded-md border border-dashed border-border p-8 text-center text-xs text-muted">
                    Click <strong>Generate ATS Pack</strong> to synthesize a JD-tailored PDF/DOCX resume,
                    cover letter, screening Q&A, and referral note grounded in your Profile Vault.
                  </div>
                )}
              </div>
            )}
          </div>
        </motion.aside>
      </motion.div>
    </AnimatePresence>
  );
}
