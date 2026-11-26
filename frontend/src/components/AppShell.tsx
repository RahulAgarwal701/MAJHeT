import { useEffect } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { AnimatePresence, motion } from "motion/react";
import clsx from "clsx";
import {
  Briefcase, Building2, FileText, Inbox, LayoutDashboard, LogOut, Mic, Send, Sparkles, UserRound, Wand2,
} from "lucide-react";
import { api } from "../api/client";
import { useAuth, useUserId } from "../lib/auth";
import { initials } from "../lib/format";
import { Backdrop } from "./Backdrop";

const NAV = [
  { to: "/", label: "Overview", icon: LayoutDashboard, end: true },
  { to: "/ask", label: "Ask the crew", icon: Wand2 },
  { to: "/approvals", label: "Approvals", icon: Inbox, badge: true },
  { to: "/jobs", label: "Jobs", icon: Briefcase },
  { to: "/companies", label: "Companies", icon: Building2 },
  { to: "/applications", label: "Applications", icon: Send },
  { to: "/drafts", label: "Drafts", icon: FileText },
  { to: "/interview", label: "Interview", icon: Mic },
  { to: "/profile", label: "Profile", icon: UserRound },
];
const MOBILE = ["/", "/ask", "/approvals", "/jobs", "/profile"];

function EmailModePill() {
  const uid = useUserId();
  const { data } = useQuery({ queryKey: ["email-settings", uid], queryFn: () => api.emailSettings(uid), staleTime: 60_000 });
  if (!data) return null;
  const cfg = {
    dry_run: { text: "Dry run · nothing is sent", cls: "bg-mint-500/12 text-mint-300 ring-mint-400/25" },
    redirect: { text: "Test mode · to your inbox", cls: "bg-amber-glow/10 text-amber-glow ring-amber-glow/25" },
    live: { text: "LIVE · emails employers", cls: "bg-rose-glow/15 text-rose-glow ring-rose-glow/40" },
  }[data.mode];
  return (
    <span title="Where approved emails go (EMAIL_MODE in .env)"
      className={clsx("hidden items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold ring-1 sm:inline-flex", cfg.cls)}>
      <span className="size-1.5 rounded-full bg-current" /> {cfg.text}
    </span>
  );
}

export function AppShell() {
  const { user, logout } = useAuth();
  const uid = useUserId();
  const navigate = useNavigate();
  const location = useLocation();
  const { data: pending } = useQuery({ queryKey: ["approvals", uid], queryFn: () => api.approvals(uid), refetchInterval: 30_000 });
  const pendingCount = pending?.length ?? 0;
  useEffect(() => { window.scrollTo({ top: 0 }); }, [location.pathname]);

  return (
    <div className="min-h-dvh">
      <Backdrop />
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 flex-col border-r border-white/6 bg-ink-950/60 px-4 py-6 backdrop-blur-xl lg:flex">
        <button onClick={() => navigate("/")} className="mb-8 flex items-center gap-2.5 px-2 text-left">
          <span className="grid size-9 place-items-center rounded-xl bg-gradient-to-br from-brand-500 to-mint-500 shadow-lg shadow-brand-600/30">
            <Briefcase className="size-5 text-white" />
          </span>
          <span>
            <span className="block font-display text-lg font-bold leading-none">MAJHeT</span>
            <span className="text-xs text-mist-400">AI job search crew</span>
          </span>
        </button>
        <nav className="flex flex-1 flex-col gap-1" aria-label="Main">
          {NAV.map(({ to, label, icon: Icon, end, badge }) => (
            <NavLink key={to} to={to} end={end}
              className={({ isActive }) => clsx(
                "group relative flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition",
                isActive ? "text-white" : "text-mist-400 hover:bg-white/5 hover:text-mist-100")}>
              {({ isActive }) => (
                <>
                  {isActive && <motion.span layoutId="nav-active" className="absolute inset-0 rounded-xl bg-gradient-to-r from-brand-500/25 to-brand-500/5 ring-1 ring-brand-400/30" transition={{ type: "spring", stiffness: 400, damping: 34 }} />}
                  <Icon className="relative size-4.5" />
                  <span className="relative">{label}</span>
                  {badge && pendingCount > 0 && (
                    <span className="relative ml-auto rounded-full bg-rose-glow px-2 py-0.5 text-[11px] font-bold text-white">{pendingCount}</span>
                  )}
                </>
              )}
            </NavLink>
          ))}
        </nav>
        <div className="glass mt-4 flex items-center gap-3 p-3">
          <span className="grid size-9 place-items-center rounded-full bg-brand-500/20 text-sm font-bold text-brand-300">{initials(user?.full_name ?? "")}</span>
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-semibold">{user?.full_name}</p>
            <p className="truncate text-xs text-mist-400">{user?.email}</p>
          </div>
          <button onClick={() => logout().then(() => navigate("/login"))} className="rounded-lg p-2 text-mist-400 hover:bg-white/5 hover:text-white" aria-label="Log out" title="Log out">
            <LogOut className="size-4" />
          </button>
        </div>
      </aside>

      <div className="lg:pl-64">
      <header className="sticky top-0 z-20 border-b border-white/6 bg-ink-950/70 backdrop-blur-xl">
        <div className="mx-auto flex h-14 max-w-6xl items-center gap-3 px-4 sm:px-6">
          <span className="flex items-center gap-2 font-display font-bold lg:hidden">
            <span className="grid size-7 place-items-center rounded-lg bg-gradient-to-br from-brand-500 to-mint-500"><Briefcase className="size-4 text-white" /></span>
            MAJHeT
          </span>
          <button onClick={() => navigate("/ask")}
            className="ml-auto hidden w-72 items-center gap-2 rounded-xl border border-white/10 bg-white/5 px-3 py-1.5 text-sm text-mist-400 transition hover:border-brand-400/40 md:flex">
            <Sparkles className="size-4 text-brand-300" /> Ask the crew anything...
          </button>
          <div className="ml-auto flex items-center gap-2 md:ml-0">
            <EmailModePill />
            <button onClick={() => logout().then(() => navigate("/login"))} className="rounded-lg p-2 text-mist-400 hover:bg-white/5 lg:hidden" aria-label="Log out">
              <LogOut className="size-4" />
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 pb-28 pt-6 sm:px-6 lg:pb-12">
        <AnimatePresence mode="wait">
          <motion.div key={location.pathname} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -6 }}
            transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}>
            <Outlet />
          </motion.div>
        </AnimatePresence>
      </main>
      </div>

      <nav className="fixed inset-x-3 bottom-3 z-30 flex justify-around rounded-2xl border border-white/10 bg-ink-900/90 p-1.5 backdrop-blur-xl lg:hidden" aria-label="Mobile">
        {NAV.filter((n) => MOBILE.includes(n.to)).map(({ to, label, icon: Icon, end, badge }) => (
          <NavLink key={to} to={to} end={end}
            className={({ isActive }) => clsx("relative flex flex-1 flex-col items-center gap-0.5 rounded-xl py-1.5 text-[11px] font-medium",
              isActive ? "bg-brand-500/20 text-white" : "text-mist-400")}>
            <Icon className="size-5" />
            {label.split(" ")[0]}
            {badge && pendingCount > 0 && <span className="absolute right-3 top-1 size-2 rounded-full bg-rose-glow" />}
          </NavLink>
        ))}
      </nav>
    </div>
  );
}
