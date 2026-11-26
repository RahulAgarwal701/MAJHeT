import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { motion } from "motion/react";
import { Check, FileText, Save, X } from "lucide-react";
import { api } from "../api/client";
import type { Doc } from "../api/types";
import { useUserId } from "../lib/auth";
import { useToast } from "../lib/toast";
import { humanize, timeAgo } from "../lib/format";
import { EmptyState, PageHeader, Skeleton, Spinner, StatusBadge } from "../components/ui";

const KINDS = [
  ["", "All"], ["resume", "Resumes"], ["application_email", "Emails"], ["follow_up_email", "Follow-ups"],
  ["learning_plan", "Learning plans"], ["interview_plan", "Interview plans"],
] as const;

function Editor({ docId, onSaved }: { docId: number; onSaved: (d: Doc) => void }) {
  const uid = useUserId();
  const qc = useQueryClient();
  const toast = useToast();
  const doc = useQuery({ queryKey: ["document", uid, docId], queryFn: () => api.document(uid, docId) });
  const [text, setText] = useState("");
  useEffect(() => { if (doc.data) setText(doc.data.content); }, [doc.data]);
  const refresh = () => ["documents", "approvals", "stats"].forEach((k) => qc.invalidateQueries({ queryKey: [k, uid] }));
  const save = useMutation({
    mutationFn: () => api.editDocument(uid, docId, text),
    onSuccess: (d) => { toast(`Saved as version ${d.version}. Pending approvals now use this version.`); refresh(); onSaved(d); },
    onError: (e) => toast(e instanceof Error ? e.message : "Save failed", "error"),
  });
  const decide = useMutation({
    mutationFn: (d: "approved" | "rejected") => api.decideDocument(uid, docId, d),
    onSuccess: (d) => { toast(`Draft ${d.status}.`); refresh(); qc.invalidateQueries({ queryKey: ["document", uid, docId] }); },
    onError: (e) => toast(e instanceof Error ? e.message : "Failed", "error"),
  });
  if (doc.isLoading || !doc.data) return <Skeleton className="h-[60vh]" />;
  const d = doc.data;
  const dirty = text !== d.content;
  return (
    <motion.div key={d.id} initial={{ opacity: 0, x: 10 }} animate={{ opacity: 1, x: 0 }} className="glass flex h-full flex-col p-5">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="font-semibold capitalize">{humanize(d.kind)} <span className="text-mist-400">#{d.id} · v{d.version}</span></h2>
          <p className="text-xs text-mist-400">by {d.created_by} · {timeAgo(d.created_at)}</p>
        </div>
        <StatusBadge status={d.status} />
      </div>
      <textarea aria-label="Draft text" className="input mono min-h-[50vh] flex-1 resize-y text-[13px] leading-relaxed" value={text} onChange={(e) => setText(e.target.value)} />
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-mist-400">Saving keeps the original and creates a new version.</p>
        <div className="flex flex-wrap gap-2">
          <button className="btn-primary py-2" disabled={!dirty || save.isPending} onClick={() => save.mutate()}>
            {save.isPending ? <Spinner /> : <Save className="size-4" />} Save new version
          </button>
          {d.status === "draft" && !dirty && <>
            <button className="btn-reject py-2" onClick={() => decide.mutate("rejected")} disabled={decide.isPending}><X className="size-4" /> Reject</button>
            <button className="btn-approve py-2" onClick={() => decide.mutate("approved")} disabled={decide.isPending}><Check className="size-4" /> Approve</button>
          </>}
        </div>
      </div>
    </motion.div>
  );
}

export function Drafts() {
  const uid = useUserId();
  const [params, setParams] = useSearchParams();
  const [kind, setKind] = useState("");
  const [status, setStatus] = useState("");
  const openId = Number(params.get("open")) || null;
  const docs = useQuery({ queryKey: ["documents", uid, kind, status], queryFn: () => api.documents(uid, { kind, status }) });
  const open = (id: number) => setParams({ open: String(id) }, { replace: true });

  return (
    <div>
      <PageHeader eyebrow="Review" title="Drafts" subtitle="Tailored resumes, emails and plans your crew wrote. Edit anything before it's used." />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        {KINDS.map(([k, label]) => (
          <button key={k} onClick={() => setKind(k)} aria-pressed={kind === k}
            className={`rounded-full px-3 py-1.5 text-xs font-semibold ring-1 transition ${kind === k ? "bg-brand-500/25 text-white ring-brand-400/40" : "text-mist-400 ring-white/10 hover:text-white"}`}>{label}</button>
        ))}
        <select className="input ml-auto w-auto py-1.5 text-xs" value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Filter by status">
          <option value="">Any status</option><option value="draft">Waiting for review</option><option value="approved">Approved</option><option value="rejected">Rejected</option>
        </select>
      </div>
      {docs.data?.length === 0 && !openId && (
        <EmptyState icon={<FileText className="size-6" />} title="No drafts here">Drafts appear when the crew tailors a resume, writes an email or builds a plan.</EmptyState>
      )}
      <div className="grid gap-4 lg:grid-cols-[320px_1fr]">
        <div className="max-h-[70vh] space-y-2 overflow-y-auto pr-1">
          {docs.isLoading && [0, 1, 2].map((i) => <Skeleton key={i} className="h-16" />)}
          {docs.data?.map((d) => (
            <button key={d.id} onClick={() => open(d.id)}
              className={`glass glass-hover block w-full p-3 text-left ${openId === d.id ? "border-brand-400/50 bg-brand-500/10" : ""}`}>
              <div className="flex items-center justify-between gap-2">
                <span className="truncate text-sm font-semibold capitalize">{humanize(d.kind)} #{d.id}</span>
                <StatusBadge status={d.status} />
              </div>
              <p className="mt-0.5 truncate text-xs text-mist-400">v{d.version} · {d.created_by} · {timeAgo(d.created_at)}</p>
            </button>
          ))}
        </div>
        <div>
          {openId ? <Editor docId={openId} onSaved={(d) => open(d.id)} /> : (
            docs.data && docs.data.length > 0 && <div className="glass grid h-60 place-items-center text-sm text-mist-400">Pick a draft to read or edit it.</div>
          )}
        </div>
      </div>
    </div>
  );
}
