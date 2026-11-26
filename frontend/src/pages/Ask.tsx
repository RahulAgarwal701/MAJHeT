import { useEffect, useState, type FormEvent } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, motion } from "motion/react";
import {
  ArrowRight, Bot, Brain, CheckCircle2, CircleAlert, FileText, Inbox, ListChecks, Mail, Mic, Radar, Search, Send, Sparkles, Target,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { api } from "../api/client";
import type { Run } from "../api/types";
import { useUserId } from "../lib/auth";
import { useToast } from "../lib/toast";
import { timeAgo } from "../lib/format";
import { PageHeader, Spinner, StatusBadge } from "../components/ui";

export const AGENT_ICON: Record<string, LucideIcon> = {
  find_jobs: Radar, find_similar_jobs: Search, analyze_jd: Target, skill_gap: Brain, tailor_resume: FileText,
  prepare_application: Mail, interview_prep: Mic, follow_up_email: Send, track_applications: ListChecks,
};

const EXAMPLES = [
  "Find 20 entry-level AI/ML Engineer and SDE jobs in India, rank them against my resume, find my skill gaps and prepare application emails for the top 5",
  "Find jobs matching my profile.",
  "What are my skill gaps? Build me a learning plan",
  "Tailor my resume for the top 3",
  "Prepare me for a Google SDE interview.",
  "Track my applications.",
  "Prepare a follow-up email.",
];

const WORKING = [Radar, Target, Brain, FileText, Mail];

function Working() {
  const [i, setI] = useState(0);
  useEffect(() => { const t = setInterval(() => setI((x) => (x + 1) % WORKING.length), 900); return () => clearInterval(t); }, []);
  const labels = ["Searching career boards", "Reading job descriptions", "Checking your skill gaps", "Tailoring drafts", "Preparing applications"];
  const Icon = WORKING[i];
  return (
    <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="glass flex items-center gap-4 p-5" role="status">
      <div className="relative grid size-12 place-items-center rounded-2xl bg-brand-500/15 ring-1 ring-brand-400/30">
        <span className="absolute inset-0 animate-ping rounded-2xl bg-brand-500/20" />
        <AnimatePresence mode="wait">
          <motion.span key={i} initial={{ scale: 0.6, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} exit={{ scale: 0.6, opacity: 0 }}>
            <Icon className="size-5 text-brand-300" />
          </motion.span>
        </AnimatePresence>
      </div>
      <div>
        <p className="font-semibold">The crew is on it...</p>
        <p className="text-sm text-mist-400">{labels[i]}. Live job searches can take up to a minute.</p>
      </div>
    </motion.div>
  );
}

export function RunCard({ run }: { run: Run }) {
  const navigate = useNavigate();
  return (
    <motion.div layout initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} className="glass p-5">
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-xs text-mist-400">{timeAgo(run.created_at)}{run.plan.planner ? ` · planned by ${run.plan.planner}` : ""}</p>
          <h3 className="mt-0.5 font-semibold [overflow-wrap:anywhere]">"{run.command}"</h3>
        </div>
        <StatusBadge status={run.status} />
      </div>
      {run.results.length === 0 && <p className="text-sm text-mist-400">I couldn't match that to anything I can do yet. Try one of the examples.</p>}
      <ol className="relative space-y-3">
        {run.results.map((r, i) => {
          const Icon = AGENT_ICON[r.intent] ?? Bot;
          const ok = r.status === "done";
          return (
            <motion.li key={i} initial={{ opacity: 0, x: -10 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.12 }}
              className="flex gap-3">
              <div className="flex flex-col items-center">
                <span className={`grid size-9 shrink-0 place-items-center rounded-xl ring-1 ${ok ? "bg-mint-500/12 text-mint-300 ring-mint-400/25" : "bg-amber-glow/10 text-amber-glow ring-amber-glow/25"}`}>
                  <Icon className="size-4" />
                </span>
                {i < run.results.length - 1 && <span className="mt-1 w-px flex-1 bg-white/10" />}
              </div>
              <div className="min-w-0 pb-1">
                <p className="flex items-center gap-2 text-sm font-semibold">
                  {r.agent} {ok ? <CheckCircle2 className="size-3.5 text-mint-400" /> : <CircleAlert className="size-3.5 text-amber-glow" />}
                </p>
                <p className="text-sm text-mist-300 [overflow-wrap:anywhere]">{r.message}</p>
              </div>
            </motion.li>
          );
        })}
      </ol>
      {run.execution.length > 0 && (
        <div className="mt-4 rounded-xl border border-white/8 bg-white/3 p-3 text-sm">
          <p className="mb-1 font-semibold">After your decisions</p>
          <ul className="space-y-1 text-mist-300">
            {run.execution.map((e) => (
              <li key={e.approval_id} className="[overflow-wrap:anywhere]">
                <StatusBadge status={e.decision} className="mr-2" />{e.reason ?? e.status}
              </li>
            ))}
          </ul>
        </div>
      )}
      {run.error && <p className="mt-3 text-sm text-rose-glow">{run.error}</p>}
      {run.pending_approvals.length > 0 && (
        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl bg-amber-glow/8 p-3 ring-1 ring-amber-glow/25">
          <p className="flex items-center gap-2 text-sm"><Inbox className="size-4 text-amber-glow" /> {run.pending_approvals.length} item(s) are waiting for your approval.</p>
          <button className="btn-primary py-2" onClick={() => navigate("/approvals")}>Review now <ArrowRight className="size-4" /></button>
        </div>
      )}
    </motion.div>
  );
}

export function Ask() {
  const uid = useUserId();
  const qc = useQueryClient();
  const toast = useToast();
  const location = useLocation();
  const nav = (location.state as { prompt?: string; autorun?: boolean } | null) ?? {};
  const initial = nav.prompt ?? "";
  const [text, setText] = useState(initial);
  const [last, setLast] = useState<Run | null>(null);
  const runs = useQuery({ queryKey: ["runs", uid], queryFn: () => api.runs(uid, 8) });

  const run = useMutation({
    mutationFn: (t: string) => api.command(uid, t),
    onSuccess: (r) => {
      setLast(r);
      qc.invalidateQueries({ queryKey: ["runs", uid] });
      qc.invalidateQueries({ queryKey: ["approvals", uid] });
      qc.invalidateQueries({ queryKey: ["stats", uid] });
      qc.invalidateQueries({ queryKey: ["analyses", uid] });
      qc.invalidateQueries({ queryKey: ["documents", uid] });
      qc.invalidateQueries({ queryKey: ["applications", uid] });
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Run failed", "error"),
  });

  // Buttons elsewhere (e.g. "Prepare application" on a job) can start a run directly.
  useEffect(() => {
    if (nav.autorun && initial) {
      run.mutate(initial);
      window.history.replaceState({}, "");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function submit(e?: FormEvent) {
    e?.preventDefault();
    if (text.trim().length < 3) return toast("Tell the crew what to do first.", "error");
    run.mutate(text.trim());
  }

  return (
    <div>
      <PageHeader eyebrow="Supervisor" title="Ask the crew" subtitle="One sentence is enough. The Supervisor plans the steps and hands them to the right agents." />
      <form onSubmit={submit} className="glass relative mb-6 overflow-hidden p-4 sm:p-5">
        <div className="absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-brand-400/60 to-transparent" aria-hidden />
        <label htmlFor="command" className="sr-only">Command</label>
        <div className="flex items-start gap-3">
          <Sparkles className="mt-3 size-5 shrink-0 text-brand-300" />
          <textarea id="command" rows={3} value={text} onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) submit(); }}
            placeholder="e.g. Find entry-level ML roles in Bangalore and prepare applications for the best 3"
            className="w-full resize-none bg-transparent py-2.5 text-base text-mist-100 placeholder:text-mist-400/70 focus:outline-none" />
        </div>
        <div className="mt-3 flex flex-wrap items-center justify-between gap-3 border-t border-white/6 pt-3">
          <div className="flex flex-wrap gap-1.5">
            {EXAMPLES.slice(1).map((ex) => (
              <button type="button" key={ex} onClick={() => setText(ex)} className="chip transition hover:border-brand-400/40 hover:text-white">{ex}</button>
            ))}
          </div>
          <button type="submit" className="btn-primary" disabled={run.isPending}>
            {run.isPending ? <Spinner /> : <>Run <span className="hidden text-xs opacity-70 sm:inline">⌘↵</span></>}
          </button>
        </div>
        <button type="button" onClick={() => setText(EXAMPLES[0])} className="mt-3 text-left text-xs text-brand-300 hover:text-brand-400">
          Try the full pipeline: find, rank, find gaps and prepare applications
        </button>
      </form>

      <div className="mb-8 space-y-4">
        {run.isPending && <Working />}
        {!run.isPending && last && <RunCard run={last} />}
      </div>

      <h2 className="mb-3 text-lg font-semibold">Recent runs</h2>
      <div className="space-y-3">
        {runs.data?.filter((r) => r.id !== last?.id).map((r) => (
          <details key={r.id} className="glass group p-4">
            <summary className="flex cursor-pointer list-none items-center justify-between gap-3">
              <span className="min-w-0 truncate text-sm font-medium">{r.command}</span>
              <span className="flex shrink-0 items-center gap-2 text-xs text-mist-400">{timeAgo(r.created_at)} <StatusBadge status={r.status} /></span>
            </summary>
            <div className="mt-3"><RunCard run={r} /></div>
          </details>
        ))}
        {runs.data && runs.data.length === 0 && <p className="text-sm text-mist-400">No runs yet. Try an example above.</p>}
      </div>
    </div>
  );
}
