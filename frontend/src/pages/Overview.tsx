import { Link, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { motion } from "motion/react";
import { Bar, BarChart, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import {
  Activity, ArrowRight, Briefcase, Building2, Inbox, Mic, Radar, Send, Target, TrendingUp, Wand2,
} from "lucide-react";
import { api } from "../api/client";
import { useAuth, useUserId } from "../lib/auth";
import { describeAction, timeAgo } from "../lib/format";
import { ErrorNote, item, Skeleton, Stagger } from "../components/ui";

const PIPELINE = [
  { key: "drafted", label: "Drafted" },
  { key: "pending_approval", label: "Needs you" },
  { key: "approved", label: "Approved" },
  { key: "submitted", label: "Submitted" },
  { key: "interviewing", label: "Interviewing" },
  { key: "offer", label: "Offer" },
];
const BAR_COLORS = ["#ff6b8b", "#ffc35c", "#ffc35c", "#7f96ff", "#34dfae"];

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

export function Overview() {
  const uid = useUserId();
  const { user } = useAuth();
  const navigate = useNavigate();
  const stats = useQuery({ queryKey: ["stats", uid], queryFn: () => api.stats(uid) });
  const s = stats.data;

  const kpis = [
    { label: "Needs your approval", value: s?.pending_approvals ?? 0, icon: Inbox, to: "/approvals", accent: "from-rose-glow/30" },
    { label: "Applications", value: s?.applications_total ?? 0, icon: Send, to: "/applications", accent: "from-brand-500/30" },
    { label: "Jobs analysed", value: s?.jobs_analysed ?? 0, icon: Target, to: "/jobs", accent: "from-mint-500/30" },
    { label: "Best fit", value: s?.best_fit != null ? `${Math.round(s.best_fit)}` : "-", icon: TrendingUp, to: "/jobs", accent: "from-amber-glow/30" },
  ];

  return (
    <div>
      <motion.section initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }}
        className="glass relative mb-6 overflow-hidden p-6 sm:p-8">
        <div className="absolute -right-10 -top-16 size-64 rounded-full bg-brand-500/20 blur-3xl" aria-hidden />
        <p className="text-xs font-semibold uppercase tracking-[0.18em] text-brand-300">{greeting()}</p>
        <h1 className="mt-1 text-3xl font-bold sm:text-4xl">{user?.full_name.split(" ")[0]}, your crew is ready.</h1>
        <p className="mt-2 max-w-xl text-sm text-mist-300">
          Tell it what you want in plain words. It searches, ranks, drafts and waits for your OK before anything goes out.
        </p>
        <div className="mt-5 flex flex-wrap gap-2">
          <button className="btn-primary" onClick={() => navigate("/ask", { state: { prompt: "Find jobs matching my profile, rank them against my resume and find my skill gaps" } })}>
            <Radar className="size-4" /> Find &amp; rank jobs
          </button>
          <button className="btn-ghost" onClick={() => navigate("/ask")}><Wand2 className="size-4" /> Ask anything</button>
          <button className="btn-ghost" onClick={() => navigate("/companies")}><Building2 className="size-4" /> Browse companies</button>
        </div>
      </motion.section>

      {stats.error && <ErrorNote error={stats.error} />}

      <Stagger className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
        {kpis.map(({ label, value, icon: Icon, to, accent }) => (
          <motion.div key={label} variants={item}>
            <Link to={to} className={`glass glass-hover block bg-gradient-to-br ${accent} to-transparent p-4`}>
              <Icon className="size-5 text-mist-300" />
              {stats.isLoading ? <Skeleton className="mt-3 h-8 w-12" /> :
                <p className="mt-3 font-display text-3xl font-bold">{value}</p>}
              <p className="text-xs text-mist-400">{label}</p>
            </Link>
          </motion.div>
        ))}
      </Stagger>

      <div className="grid gap-4 lg:grid-cols-3">
        <section className="glass p-5 lg:col-span-2">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-lg font-semibold">Application pipeline</h2>
            <Link to="/applications" className="text-sm text-brand-300 hover:text-brand-400">Open tracker</Link>
          </div>
          <div className="grid grid-cols-3 gap-2 sm:grid-cols-6">
            {PIPELINE.map((p, i) => {
              const n = s?.applications[p.key] ?? 0;
              return (
                <motion.div key={p.key} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.05 }}
                  className={`rounded-xl border p-3 text-center ${n ? "border-brand-400/30 bg-brand-500/10" : "border-white/8 bg-white/3"}`}>
                  <p className="font-display text-2xl font-bold">{n}</p>
                  <p className="text-[11px] text-mist-400">{p.label}</p>
                </motion.div>
              );
            })}
          </div>
          <h3 className="mb-2 mt-6 text-sm font-semibold text-mist-300">How well jobs fit your resume</h3>
          <div className="h-44">
            {s && s.jobs_analysed > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={s.fit_distribution} margin={{ left: -24, right: 8 }}>
                  <XAxis dataKey="range" stroke="#8f9bc2" fontSize={11} tickLine={false} axisLine={false} />
                  <YAxis allowDecimals={false} stroke="#8f9bc2" fontSize={11} tickLine={false} axisLine={false} />
                  <Tooltip cursor={{ fill: "rgba(255,255,255,0.04)" }} contentStyle={{ background: "#0e1530", border: "1px solid rgba(255,255,255,0.1)", borderRadius: 12 }}
                    labelStyle={{ color: "#e8ecfb" }} formatter={(v) => [`${v} jobs`, "Fit"]} />
                  <Bar dataKey="jobs" radius={[8, 8, 0, 0]}>
                    {s.fit_distribution.map((_, i) => <Cell key={i} fill={BAR_COLORS[i]} />)}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            ) : (
              <div className="grid h-full place-items-center rounded-xl border border-dashed border-white/10 text-sm text-mist-400">
                No jobs analysed yet. Ask the crew to find and rank jobs.
              </div>
            )}
          </div>
        </section>

        <section className="glass p-5">
          <h2 className="mb-3 text-lg font-semibold">Skills to work on</h2>
          {s?.top_gaps.length ? (
            <ul className="space-y-2.5">
              {s.top_gaps.slice(0, 6).map((g) => (
                <li key={g.skill}>
                  <div className="mb-1 flex justify-between text-sm"><span>{g.skill}</span><span className="text-mist-400">{g.jobs} job{g.jobs > 1 ? "s" : ""}</span></div>
                  <div className="h-1.5 overflow-hidden rounded-full bg-white/6">
                    <motion.div className="h-full rounded-full bg-gradient-to-r from-amber-glow to-rose-glow"
                      initial={{ width: 0 }} animate={{ width: `${Math.min(100, (g.jobs / (s.top_gaps[0]?.jobs || 1)) * 100)}%` }} transition={{ duration: 0.8 }} />
                  </div>
                </li>
              ))}
            </ul>
          ) : <p className="text-sm text-mist-400">Gaps appear here once jobs are analysed.</p>}
          <button className="btn-ghost mt-4 w-full" onClick={() => navigate("/ask", { state: { prompt: "What are my skill gaps? Build me a learning plan" } })}>
            Build a learning plan <ArrowRight className="size-4" />
          </button>
        </section>

        <section className="glass p-5 lg:col-span-2">
          <h2 className="mb-3 flex items-center gap-2 text-lg font-semibold"><Activity className="size-4 text-brand-300" /> Recent activity</h2>
          {s?.recent_activity.length ? (
            <ol className="relative ml-2 border-l border-white/10">
              {s.recent_activity.slice(0, 8).map((a, i) => (
                <li key={i} className="mb-3 ml-4">
                  <span className="absolute -left-[5px] mt-1.5 size-2.5 rounded-full bg-brand-400 ring-4 ring-ink-900" />
                  <p className="text-sm">{describeAction(a.action)} <span className="text-mist-400">· {a.actor === "user" ? "you" : a.actor}</span></p>
                  <p className="text-xs text-mist-400">{timeAgo(a.at)}</p>
                </li>
              ))}
            </ol>
          ) : <p className="text-sm text-mist-400">Nothing yet.</p>}
        </section>

        <section className="glass p-5">
          <h2 className="mb-3 text-lg font-semibold">Quick actions</h2>
          <div className="grid gap-2">
            {[
              { icon: Briefcase, text: "Prepare applications for my top 3", prompt: "Prepare tailored resumes and application emails for the top 3" },
              { icon: Mic, text: "Prep me for an interview", prompt: "Prepare me for a Google SDE interview." },
              { icon: Send, text: "Track my applications", prompt: "Track my applications." },
            ].map(({ icon: Icon, text, prompt }) => (
              <button key={text} onClick={() => navigate("/ask", { state: { prompt } })}
                className="flex items-center gap-3 rounded-xl border border-white/8 bg-white/3 px-3 py-2.5 text-left text-sm transition hover:border-brand-400/40 hover:bg-brand-500/10">
                <Icon className="size-4 text-brand-300" /> {text}
                <ArrowRight className="ml-auto size-4 text-mist-400" />
              </button>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}
