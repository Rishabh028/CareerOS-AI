import React, { useEffect, useState } from "react";
import { motion } from "framer-motion";
import { CheckCircle2, Sparkles, X } from "lucide-react";
import { api } from "../lib/api";

interface Props {
  jobId: string | null;
  jobTitle: string;
  organization: string;
  onClose: () => void;
}

export function PrepKitModal({ jobId, jobTitle, organization, onClose }: Props) {
  const [loading, setLoading] = useState(false);
  const [kit, setKit] = useState<any | null>(null);
  const [activeQ, setActiveQ] = useState(0);
  const [answer, setAnswer] = useState("");
  const [evalResult, setEvalResult] = useState<any | null>(null);
  const [evaluating, setEvaluating] = useState(false);

  useEffect(() => {
    if (!jobId) return;
    setLoading(true);
    setKit(null);
    setEvalResult(null);
    api
      .generatePrepKit(jobId)
      .then(setKit)
      .finally(() => setLoading(false));
  }, [jobId]);

  if (!jobId) return null;

  const currentQuestion = kit?.questions?.[activeQ];

  const handleEval = async () => {
    if (!currentQuestion || !answer.trim()) return;
    setEvaluating(true);
    try {
      const res = await api.evaluateMockAnswer(jobId, currentQuestion.question, answer);
      setEvalResult(res);
    } finally {
      setEvaluating(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4"
      onClick={onClose}
    >
      <motion.div
        initial={{ opacity: 0, scale: 0.97 }}
        animate={{ opacity: 1, scale: 1 }}
        transition={{ type: "spring", stiffness: 420, damping: 32, mass: 0.8 }}
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-3xl max-h-[88vh] bg-bg border border-border rounded-lg flex flex-col overflow-hidden"
      >
        <div className="px-5 py-3.5 border-b border-border bg-surface flex items-center justify-between">
          <div>
            <div className="text-xs font-mono text-muted">INTERVIEW COPILOT</div>
            <h3 className="text-sm font-semibold">
              {jobTitle} — {organization}
            </h3>
          </div>
          <button
            onClick={onClose}
            className="h-7 w-7 rounded border border-border hover:bg-hover flex items-center justify-center"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-4">
          {loading || !kit ? (
            <div className="space-y-3">
              <div className="h-12 rounded bg-surface animate-pulse border border-border" />
              <div className="h-32 rounded bg-surface animate-pulse border border-border" />
            </div>
          ) : (
            <>
              <div className="flex flex-wrap gap-1.5">
                {(kit.key_topics || []).map((t: string) => (
                  <span
                    key={t}
                    className="font-mono text-[11px] px-2 py-0.5 rounded border border-border bg-surface"
                  >
                    {t}
                  </span>
                ))}
              </div>

              <div className="flex gap-1.5 overflow-x-auto pb-1">
                {(kit.questions || []).map((q: any, idx: number) => (
                  <button
                    key={idx}
                    onClick={() => {
                      setActiveQ(idx);
                      setEvalResult(null);
                    }}
                    className={`px-2.5 py-1 rounded text-xs border whitespace-nowrap ${
                      activeQ === idx
                        ? "border-blue-500/50 bg-blue-500/10 text-fg"
                        : "border-border bg-surface text-muted hover:text-fg"
                    }`}
                  >
                    Q{idx + 1}: {q.category}
                  </button>
                ))}
              </div>

              {currentQuestion && (
                <div className="rounded-md border border-border bg-surface p-4 space-y-3">
                  <div className="text-xs font-semibold">{currentQuestion.question}</div>
                  <div className="text-[11px] text-muted space-y-1">
                    <div className="font-medium text-fg/80">Rubric Checkpoints:</div>
                    {(currentQuestion.expected_points || []).map((pt: string, i: number) => (
                      <div key={i} className="flex items-center gap-1.5">
                        <CheckCircle2 className="w-3 h-3 text-emerald-500" />
                        <span>{pt}</span>
                      </div>
                    ))}
                  </div>

                  <textarea
                    rows={4}
                    value={answer}
                    onChange={(e) => setAnswer(e.target.value)}
                    placeholder="Draft your mock answer here (reference your real project metrics and architecture)..."
                    className="w-full rounded border border-border bg-bg p-2.5 text-xs outline-none focus:border-blue-500"
                  />

                  <div className="flex justify-end">
                    <button
                      onClick={handleEval}
                      disabled={evaluating || !answer.trim()}
                      className="h-7 px-3 rounded bg-blue-600 hover:bg-blue-500 text-white text-xs font-medium flex items-center gap-1.5 disabled:opacity-50"
                    >
                      <Sparkles className="w-3.5 h-3.5" />
                      {evaluating ? "Evaluating..." : "Evaluate Answer"}
                    </button>
                  </div>

                  {evalResult && (
                    <div className="rounded border border-border bg-bg p-3 space-y-2 text-xs">
                      <div className="flex items-center justify-between">
                        <span className="font-semibold">Mock Evaluation</span>
                        <span className="font-mono tabular-nums text-emerald-400">
                          {evalResult.score}/100
                        </span>
                      </div>
                      <div>
                        <span className="text-emerald-400 font-medium">Strengths: </span>
                        <span className="text-muted">{(evalResult.strengths || []).join(" ")}</span>
                      </div>
                      <div>
                        <span className="text-amber-400 font-medium">Improve: </span>
                        <span className="text-muted">{(evalResult.improvements || []).join(" ")}</span>
                      </div>
                      <div>
                        <span className="text-blue-400 font-medium">Follow-up: </span>
                        <span className="text-muted">{evalResult.model_followup}</span>
                      </div>
                    </div>
                  )}
                </div>
              )}
            </>
          )}
        </div>
      </motion.div>
    </div>
  );
}
