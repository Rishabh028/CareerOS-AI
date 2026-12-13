import React, { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import {
  Activity,
  Briefcase,
  Command,
  Kanban,
  LogOut,
  Moon,
  Search,
  ShieldCheck,
  Sun,
  UserCheck,
} from "lucide-react";
import { AnimatePresence, motion } from "framer-motion";
import { clearAuthSession, getStoredUser } from "../lib/api";

interface ShellProps {
  children: React.ReactNode;
}

const NAV_ITEMS = [
  { to: "/", label: "Eligible Feed", icon: Briefcase, shortcut: "G F" },
  { to: "/tracker", label: "App Tracker", icon: Kanban, shortcut: "G T" },
  { to: "/profile", label: "Profile Vault", icon: UserCheck, shortcut: "G P" },
  { to: "/agents", label: "Agents & Audit", icon: Activity, shortcut: "G A" },
];

export function Shell({ children }: ShellProps) {
  const location = useLocation();
  const navigate = useNavigate();
  const [dark, setDark] = useState(true);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [cmdQuery, setCmdQuery] = useState("");

  useEffect(() => {
    const root = document.documentElement;
    if (dark) root.classList.add("dark");
    else root.classList.remove("dark");
  }, [dark]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((prev) => !prev);
      } else if (e.key === "Escape") {
        setPaletteOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const commands = [
    ...NAV_ITEMS.map((item) => ({
      id: item.to,
      label: `Go to ${item.label}`,
      hint: item.shortcut,
      action: () => navigate(item.to),
    })),
    {
      id: "toggle-theme",
      label: dark ? "Switch to Light Mode" : "Switch to Dark Mode",
      hint: "Theme",
      action: () => setDark((d) => !d),
    },
  ].filter((c) => c.label.toLowerCase().includes(cmdQuery.toLowerCase()));

  return (
    <div className="min-h-screen bg-bg text-fg flex flex-col">
      {/* Top Bar */}
      <header className="sticky top-0 z-30 h-12 border-b border-border bg-bg/95 backdrop-blur-sm px-4 flex items-center justify-between">
        <div className="flex items-center gap-6">
          <Link to="/" className="flex items-center gap-2 font-semibold text-sm tracking-tight">
            <span className="h-5 w-5 rounded border border-border bg-surface flex items-center justify-center">
              <ShieldCheck className="w-3.5 h-3.5 text-emerald-500" />
            </span>
            <span>CareerOS</span>
            <span className="font-mono text-[10px] px-1.5 py-0.5 rounded border border-border text-muted">
              v1.0
            </span>
          </Link>

          <nav className="hidden md:flex items-center gap-1">
            {NAV_ITEMS.map((item) => {
              const active = location.pathname === item.to;
              const Icon = item.icon;
              return (
                <Link
                  key={item.to}
                  to={item.to}
                  className={`relative px-2.5 py-1.5 rounded text-xs font-medium flex items-center gap-1.5 transition-colors ${
                    active ? "text-fg" : "text-muted hover:text-fg hover:bg-hover"
                  }`}
                >
                  {active && (
                    <motion.span
                      layoutId="nav-active-pill"
                      transition={{ type: "spring", stiffness: 420, damping: 32, mass: 0.8 }}
                      className="absolute inset-0 rounded bg-hover border border-border -z-10"
                    />
                  )}
                  <Icon className="w-3.5 h-3.5" />
                  <span>{item.label}</span>
                </Link>
              );
            })}
          </nav>
        </div>

        <div className="flex items-center gap-2">
          {getStoredUser() && (
            <span className="hidden lg:inline font-mono text-[11px] text-muted px-2 py-0.5 rounded border border-border bg-surface">
              {getStoredUser()?.email}
            </span>
          )}
          <button
            onClick={() => setPaletteOpen(true)}
            className="h-7 px-2.5 rounded border border-border bg-surface hover:bg-hover text-xs text-muted flex items-center gap-2 transition-colors"
          >
            <Search className="w-3 h-3" />
            <span className="hidden sm:inline">Command</span>
            <kbd className="font-mono text-[10px] px-1 py-0.2 rounded border border-border bg-bg">
              Ctrl K
            </kbd>
          </button>

          <button
            onClick={() => setDark((d) => !d)}
            aria-label="Toggle theme"
            className="h-7 w-7 rounded border border-border bg-surface hover:bg-hover flex items-center justify-center text-muted hover:text-fg transition-colors"
          >
            {dark ? <Sun className="w-3.5 h-3.5" /> : <Moon className="w-3.5 h-3.5" />}
          </button>

          <button
            onClick={() => clearAuthSession()}
            title="Sign out"
            className="h-7 px-2 rounded border border-border bg-surface hover:bg-hover text-xs text-muted hover:text-fg flex items-center gap-1 transition-colors"
          >
            <LogOut className="w-3.5 h-3.5" />
          </button>
        </div>
      </header>

      {/* Mobile Nav */}
      <div className="md:hidden border-b border-border bg-surface px-2 py-1.5 flex items-center gap-1 overflow-x-auto">
        {NAV_ITEMS.map((item) => {
          const active = location.pathname === item.to;
          return (
            <Link
              key={item.to}
              to={item.to}
              className={`px-2.5 py-1 rounded text-xs whitespace-nowrap ${
                active ? "bg-hover text-fg border border-border" : "text-muted"
              }`}
            >
              {item.label}
            </Link>
          );
        })}
      </div>

      <main className="flex-1 max-w-[1440px] w-full mx-auto px-4 sm:px-6 py-5">{children}</main>

      {/* Global Command Palette */}
      <AnimatePresence>
        {paletteOpen && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 z-50 bg-black/60 flex items-start justify-center pt-[16vh] px-4"
            onClick={() => setPaletteOpen(false)}
          >
            <motion.div
              initial={{ opacity: 0, scale: 0.97, y: -8 }}
              animate={{ opacity: 1, scale: 1, y: 0 }}
              exit={{ opacity: 0, scale: 0.97, y: -8 }}
              transition={{ type: "spring", stiffness: 420, damping: 32, mass: 0.8 }}
              onClick={(e) => e.stopPropagation()}
              className="w-full max-w-lg rounded-lg border border-border bg-surface overflow-hidden"
            >
              <div className="flex items-center gap-2 px-3 py-2.5 border-b border-border">
                <Command className="w-4 h-4 text-muted" />
                <input
                  autoFocus
                  value={cmdQuery}
                  onChange={(e) => setCmdQuery(e.target.value)}
                  placeholder="Type a command or jump to view..."
                  className="w-full bg-transparent text-sm outline-none placeholder:text-muted"
                />
              </div>
              <div className="p-1.5 max-h-72 overflow-y-auto">
                {commands.map((cmd) => (
                  <button
                    key={cmd.id}
                    onClick={() => {
                      cmd.action();
                      setPaletteOpen(false);
                      setCmdQuery("");
                    }}
                    className="w-full flex items-center justify-between px-3 py-2 rounded text-xs hover:bg-hover text-left transition-colors"
                  >
                    <span>{cmd.label}</span>
                    <span className="font-mono text-[10px] text-muted">{cmd.hint}</span>
                  </button>
                ))}
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
