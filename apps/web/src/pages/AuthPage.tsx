import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { motion } from "framer-motion";
import { ShieldCheck } from "lucide-react";
import { api } from "../lib/api";

interface Props {
  onSuccess: (isNewUser: boolean) => void;
}

export function AuthPage({ onSuccess }: Props) {
  const [mode, setMode] = useState<"login" | "register">("register");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [googleUrl, setGoogleUrl] = useState<string | null>(null);
  const [googleLoading, setGoogleLoading] = useState(false);

  useEffect(() => {
    api
      .getGoogleLoginUrl()
      .then((res) => {
        if (res.configured && res.auth_url) setGoogleUrl(res.auth_url);
      })
      .catch(() => {});
  }, []);

  const handleGoogleLogin = async () => {
    if (googleUrl) {
      window.location.href = googleUrl;
      return;
    }
    setError(null);
    setGoogleLoading(true);
    try {
      const res = await api.getGoogleLoginUrl();
      if (res.configured && res.auth_url) {
        window.location.href = res.auth_url;
        return;
      }
      setError(
        res.message ||
          "Google Sign-In is not configured on the backend (missing GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET)."
      );
    } catch (err: any) {
      setError(
        `Could not reach backend (${err?.message || "Network/CORS error"}). Check VITE_API_BASE_URL and Render CORS_ORIGINS.`
      );
    } finally {
      setGoogleLoading(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      if (mode === "register") {
        await api.register(fullName, email, password);
        onSuccess(true);
      } else {
        await api.login(email, password);
        onSuccess(false);
      }
    } catch (err: any) {
      let msg = err?.message || "Authentication failed";
      try {
        const parsed = JSON.parse(msg);
        msg = parsed.detail || msg;
      } catch {
        // plain string
      }
      setError(msg);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-bg text-fg flex items-center justify-center px-4">
      <motion.div
        initial={{ opacity: 0, y: 8 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ type: "spring", stiffness: 420, damping: 32, mass: 0.8 }}
        className="w-full max-w-md rounded-lg border border-border bg-surface p-6 space-y-5"
      >
        <div className="space-y-1.5">
          <div className="flex items-center gap-2 text-sm font-semibold">
            <span className="h-6 w-6 rounded border border-border bg-bg flex items-center justify-center">
              <ShieldCheck className="w-4 h-4 text-emerald-500" />
            </span>
            <span>CareerOS AI</span>
            <span className="font-mono text-[10px] px-1.5 py-0.5 rounded border border-border text-muted">
              MULTI-USER
            </span>
          </div>
          <h1 className="text-base font-semibold">
            {mode === "register"
              ? "Create your personal CareerOS vault"
              : "Sign in to your CareerOS vault"}
          </h1>
          <p className="text-xs text-muted">
            Add your education, skills, and resume to get an evidence-backed eligible job feed across
            Private MNCs, Startups, PSUs, and Government roles.
          </p>
        </div>

        <div className="grid grid-cols-2 rounded border border-border bg-bg p-0.5 text-xs">
          <button
            type="button"
            onClick={() => {
              setMode("register");
              setError(null);
            }}
            className={`py-1.5 rounded font-medium ${
              mode === "register" ? "bg-surface text-fg border border-border" : "text-muted"
            }`}
          >
            Create Account
          </button>
          <button
            type="button"
            onClick={() => {
              setMode("login");
              setError(null);
            }}
            className={`py-1.5 rounded font-medium ${
              mode === "login" ? "bg-surface text-fg border border-border" : "text-muted"
            }`}
          >
            Sign In
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3 text-xs">
          {mode === "register" && (
            <label className="block space-y-1">
              <span className="text-[11px] text-muted">Full Name</span>
              <input
                required
                minLength={2}
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Rishabh Rajak"
                className="w-full h-9 px-3 rounded border border-border bg-bg outline-none focus:border-blue-500"
              />
            </label>
          )}

          <label className="block space-y-1">
            <span className="text-[11px] text-muted">Email</span>
            <input
              required
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@example.com"
              className="w-full h-9 px-3 rounded border border-border bg-bg outline-none focus:border-blue-500"
            />
          </label>

          <label className="block space-y-1">
            <span className="text-[11px] text-muted">Password</span>
            <input
              required
              minLength={6}
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Minimum 6 characters"
              className="w-full h-9 px-3 rounded border border-border bg-bg outline-none focus:border-blue-500"
            />
          </label>

          {error && (
            <div className="rounded border border-red-500/40 bg-red-500/10 px-3 py-2 text-[11px] text-red-400">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full h-9 rounded bg-emerald-600 hover:bg-emerald-500 text-white font-medium disabled:opacity-50"
          >
            {loading
              ? "Please wait..."
              : mode === "register"
              ? "Create Account & Set Up Profile"
              : "Sign In"}
          </button>
        </form>

        <div className="relative flex items-center py-1">
          <div className="flex-grow border-t border-border" />
          <span className="px-2 text-[10px] font-mono text-muted">OR</span>
          <div className="flex-grow border-t border-border" />
        </div>

        <button
          type="button"
          disabled={googleLoading}
          onClick={handleGoogleLogin}
          className="w-full h-9 rounded border border-border bg-bg hover:bg-hover text-xs font-medium flex items-center justify-center gap-2 transition-colors disabled:opacity-50"
        >
          <span>{googleLoading ? "Connecting to Google..." : "Continue with Google"}</span>
        </button>

        <div className="pt-1 flex items-center justify-center gap-3 text-[11px] text-muted">
          <Link to="/privacy" className="hover:text-fg underline-offset-2 hover:underline">
            Privacy Policy
          </Link>
          <span>·</span>
          <Link to="/terms" className="hover:text-fg underline-offset-2 hover:underline">
            Terms of Service
          </Link>
        </div>
      </motion.div>
    </div>
  );
}
