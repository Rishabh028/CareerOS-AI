import React from "react";
import { Link } from "react-router-dom";
import { ShieldCheck } from "lucide-react";

interface Props {
  mode: "privacy" | "terms";
}

export function LegalPage({ mode }: Props) {
  const isPrivacy = mode === "privacy";

  return (
    <div className="min-h-screen bg-bg text-fg flex items-center justify-center px-4 py-10">
      <div className="w-full max-w-2xl rounded-lg border border-border bg-surface p-6 space-y-4 text-xs leading-relaxed">
        <div className="flex items-center justify-between border-b border-border pb-3">
          <div className="flex items-center gap-2 text-sm font-semibold">
            <ShieldCheck className="w-4 h-4 text-emerald-500" />
            <span>CareerOS AI — {isPrivacy ? "Privacy Policy" : "Terms of Service"}</span>
          </div>
          <Link
            to="/"
            className="px-2.5 py-1 rounded border border-border bg-bg hover:bg-hover text-[11px] font-medium"
          >
            Back to App
          </Link>
        </div>

        {isPrivacy ? (
          <div className="space-y-3 text-muted">
            <p className="text-fg font-medium">Last updated: December 2026</p>
            <p>
              CareerOS AI is a personal career management and job eligibility workspace. We collect
              only the account information you explicitly provide (name, email address, career
              profile details, uploaded resumes/transcripts, and tracked applications).
            </p>
            <p>
              <strong className="text-fg">Google Sign-In:</strong> Used strictly to authenticate
              your account (`openid`, `email`, `profile`).
            </p>
            <p>
              <strong className="text-fg">Optional Gmail Read-Only Sync:</strong> If you explicitly
              connect Gmail inside Profile settings (`gmail.readonly`), CareerOS AI reads job
              application status emails solely to update your personal application tracker. We never
              sell, share, or use your Google user data for advertising or third-party model
              training.
            </p>
            <p>
              <strong className="text-fg">Data Control:</strong> You may disconnect Gmail OAuth or
              delete your data at any time from your account settings. Contact:{" "}
              <span className="text-fg font-mono">rishabhrajak2004@gmail.com</span>.
            </p>
          </div>
        ) : (
          <div className="space-y-3 text-muted">
            <p className="text-fg font-medium">Last updated: December 2026</p>
            <p>
              CareerOS AI helps candidates organize career documents, evaluate job eligibility rules,
              prepare tailored resumes, and track applications.
            </p>
            <p>
              <strong className="text-fg">Human-in-the-Loop Responsibility:</strong> All automated
              eligibility scores, tailored documents, and Chrome Extension form autofills are
              assistive drafts. You are responsible for reviewing accuracy and confirming final
              submissions on third-party portals.
            </p>
            <p>
              <strong className="text-fg">Acceptable Use:</strong> Do not use the service for
              automated spam, scraping in violation of portal terms, or unauthorized access.
            </p>
          </div>
        )}
      </div>
    </div>
  );
}
