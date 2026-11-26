import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { motion } from "motion/react";
import { ExternalLink, Kanban, List, Mail, Send } from "lucide-react";
import { api } from "../api/client";
import type { Application } from "../api/types";
import { useUserId } from "../lib/auth";
import { useToast } from "../lib/toast";
import { humanize, timeAgo } from "../lib/format";
import { EmptyState, PageHeader, Skeleton, StatusBadge } from "../components/ui";

const COLUMNS = [
  { key: "prep", label: "Preparing", statuses: ["shortlisted", "drafted", "pending_approval"] },
  { key: "ready", label: "Approved", statuses: ["approved"] },
  { key: "sent", label: "Submitted", statuses: ["submitted"] },
  { key: "talks", label: "Interviewing", statuses: ["interviewing"] },
  { key: "closed", label: "Closed", statuses: ["offer", "rejected", "withdrawn", "declined_by_user"] },
];
const SETTABLE = ["shortlisted", "submitted", "interviewing", "offer", "rejected", "withdrawn"];

function AppCard({ a }: { a: Application }) {
  const uid = useUserId();
  const qc = useQueryClient();
  const toast = useToast();
  const update = useMutation({
    mutationFn: (body: Partial<Pick<Application, "status" | "recipient_email">>) => api.updateApplication(uid, a.id, body),
    onSuccess: () => { toast("Saved."); qc.invalidateQueries({ queryKey: ["applications", uid] }); qc.invalidateQueries({ queryKey: ["stats", uid] }); },
    onError: (e) => toast(e instanceof Error ? e.message : "Failed", "error"),
  });
  const last = a.deliveries.at(-1);
  return (
    <motion.div layout initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="glass p-4">
      <p className="font-semibold leading-snug [overflow-wrap:anywhere]">{a.title}</p>
      <p className="text-sm text-mist-300">{a.company}</p>
      <div className="mt-2 flex flex-wrap items-center gap-2"><StatusBadge status={a.status} />
        <span className="text-xs text-mist-400">{timeAgo(a.updated_at)}</span></div>
      {last && <p className="mt-2 text-xs text-mist-400">{last.error ? `Send failed: ${last.error}` : `${last.kind} · ${humanize(last.mode ?? "")}`}</p>}
      <div className="mt-3 space-y-2 text-xs">
        {a.recipient_email ? <p className="flex items-center gap-1.5 text-mist-300"><Mail className="size-3.5" />{a.recipient_email}</p>
          : a.apply_url ? <a href={a.apply_url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 font-semibold text-brand-300 hover:text-brand-400">Apply on website <ExternalLink className="size-3" /></a> : null}
        <select className="input py-1.5 text-xs" value="" aria-label={`Update status for ${a.title}`}
          onChange={(e) => e.target.value && update.mutate({ status: e.target.value })}>
          <option value="">Move to...</option>
          {SETTABLE.map((s) => <option key={s} value={s}>{humanize(s)}</option>)}
        </select>
        {["shortlisted", "drafted", "declined_by_user"].includes(a.status) && (
          <button className="text-brand-300 hover:text-brand-400" onClick={() => {
            const v = window.prompt("Email address the job posting says to apply to:", a.recipient_email ?? "");
            if (v !== null) update.mutate({ recipient_email: v.trim() || null });
          }}>Set apply-by email</button>
        )}
      </div>
    </motion.div>
  );
}

export function Applications() {
  const uid = useUserId();
  const navigate = useNavigate();
  const [view, setView] = useState<"board" | "list">("board");
  const q = useQuery({ queryKey: ["applications", uid], queryFn: () => api.applications(uid) });
  const apps = q.data ?? [];

  return (
    <div>
      <PageHeader eyebrow="Tracker" title="Applications" subtitle="Every application your crew prepared, and where each one stands."
        actions={
          <div className="inline-flex rounded-xl bg-white/5 p-1">
            {([["board", Kanban], ["list", List]] as const).map(([v, Icon]) => (
              <button key={v} onClick={() => setView(v)} aria-pressed={view === v}
                className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm ${view === v ? "bg-brand-500/25 text-white" : "text-mist-400"}`}>
                <Icon className="size-4" /> {v === "board" ? "Board" : "List"}
              </button>
            ))}
          </div>
        } />
      {q.isLoading && <Skeleton className="h-72" />}
      {q.data && apps.length === 0 && (
        <EmptyState icon={<Send className="size-6" />} title="No applications yet"
          action={<button className="btn-primary" onClick={() => navigate("/ask", { state: { prompt: "Find jobs matching my profile, rank them and prepare application emails for the top 3" } })}>Start applying</button>}>
          Ask the crew to find jobs and prepare applications. They'll show up here.
        </EmptyState>
      )}
      {apps.length > 0 && view === "board" && (
        <div className="-mx-4 flex snap-x gap-4 overflow-x-auto px-4 pb-4 sm:mx-0 sm:px-0">
          {COLUMNS.map((col) => {
            const items = apps.filter((a) => col.statuses.includes(a.status));
            return (
              <section key={col.key} className="w-72 shrink-0 snap-start">
                <h2 className="mb-3 flex items-center justify-between px-1 text-sm font-semibold text-mist-300">
                  {col.label}<span className="rounded-full bg-white/8 px-2 text-xs">{items.length}</span>
                </h2>
                <div className="min-h-24 space-y-3 rounded-2xl border border-dashed border-white/8 p-2">
                  {items.map((a) => <AppCard key={a.id} a={a} />)}
                </div>
              </section>
            );
          })}
        </div>
      )}
      {apps.length > 0 && view === "list" && (
        <div className="glass overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-xs uppercase tracking-wider text-mist-400">
              <tr><th className="p-4">Job</th><th className="p-4">Status</th><th className="p-4">Apply by</th><th className="p-4">Updated</th></tr>
            </thead>
            <tbody>
              {apps.map((a) => (
                <tr key={a.id} className="border-t border-white/6">
                  <td className="p-4"><p className="font-semibold">{a.title}</p><p className="text-mist-400">{a.company}</p></td>
                  <td className="p-4"><StatusBadge status={a.status} /></td>
                  <td className="p-4">{a.recipient_email ?? (a.apply_url ? <a className="text-brand-300" href={a.apply_url} target="_blank" rel="noopener noreferrer">Website</a> : "-")}</td>
                  <td className="p-4 text-mist-400">{timeAgo(a.updated_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
