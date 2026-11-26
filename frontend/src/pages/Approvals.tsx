import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, motion } from "motion/react";
import { Check, ExternalLink, FileText, Inbox, Mail, PenLine, ShieldCheck, X } from "lucide-react";
import { api } from "../api/client";
import type { Approval } from "../api/types";
import { useUserId } from "../lib/auth";
import { useToast } from "../lib/toast";
import { timeAgo } from "../lib/format";
import { EmptyState, PageHeader, Skeleton, Spinner } from "../components/ui";

function Preview({ text }: { text: string | null | undefined }) {
  return <pre className="mono max-h-80 overflow-auto whitespace-pre-wrap rounded-xl border border-white/8 bg-ink-950/70 p-4 text-[13px] leading-relaxed text-mist-300 [overflow-wrap:anywhere]">{text || "No draft."}</pre>;
}

function ApprovalCard({ a }: { a: Approval }) {
  const uid = useUserId();
  const qc = useQueryClient();
  const toast = useToast();
  const navigate = useNavigate();
  const [tab, setTab] = useState<"email" | "resume">("email");
  const isApp = a.target_type === "application";
  const app = useQuery({ queryKey: ["application", uid, a.target_id], queryFn: () => api.application(uid, a.target_id), enabled: isApp });
  const doc = useQuery({ queryKey: ["document", uid, a.target_id], queryFn: () => api.document(uid, a.target_id), enabled: !isApp });

  const decide = useMutation({
    mutationFn: (d: "approved" | "rejected") => api.decide(uid, a.id, d),
    onSuccess: (run, d) => {
      const ex = run.execution.find((e) => e.approval_id === a.id);
      const left = run.pending_approvals.length;
      const verb = d === "approved" ? "Approved" : "Rejected";
      toast(ex?.reason ? `${verb}: ${ex.reason}`
        : left > 0 ? `${verb}. It's applied once you've decided the other ${left} item${left > 1 ? "s" : ""} from this run.`
        : d === "approved" ? "Approved." : "Rejected. Nothing was sent.");
      ["approvals", "stats", "applications", "documents", "runs"].forEach((k) => qc.invalidateQueries({ queryKey: [k, uid] }));
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Failed", "error"),
  });

  const editId = isApp ? (tab === "email" ? app.data?.email_document_id : app.data?.resume_document_id) : a.target_id;

  return (
    <motion.article layout initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, x: decide.variables === "approved" ? 80 : -80, transition: { duration: 0.25 } }}
      className="glass overflow-hidden">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-white/6 p-5">
        <div className="min-w-0">
          <p className="text-xs text-mist-400">{a.requested_by} · {timeAgo(a.created_at)}</p>
          <h3 className="mt-0.5 font-semibold [overflow-wrap:anywhere]">{a.summary}</h3>
        </div>
        {isApp && app.data?.apply_url && (
          <a href={app.data.apply_url} target="_blank" rel="noopener noreferrer" className="btn-ghost py-1.5 text-xs">
            Job posting <ExternalLink className="size-3.5" />
          </a>
        )}
      </div>
      <div className="p-5">
        {isApp && (
          <div className="mb-3 inline-flex rounded-xl bg-white/5 p-1" role="tablist">
            {(["email", "resume"] as const).map((t) => (
              <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)}
                className={`relative rounded-lg px-3 py-1.5 text-sm font-medium ${tab === t ? "text-white" : "text-mist-400"}`}>
                {tab === t && <motion.span layoutId={`tab-${a.id}`} className="absolute inset-0 rounded-lg bg-brand-500/25 ring-1 ring-brand-400/30" />}
                <span className="relative flex items-center gap-1.5">{t === "email" ? <Mail className="size-3.5" /> : <FileText className="size-3.5" />}{t === "email" ? "Email" : "Tailored resume"}</span>
              </button>
            ))}
          </div>
        )}
        {(isApp ? app.isLoading : doc.isLoading) ? <Skeleton className="h-40" /> :
          <Preview text={isApp ? (tab === "email" ? app.data?.email_draft : app.data?.resume_draft) : doc.data?.content} />}
        {isApp && app.data && (
          <p className="mt-3 text-sm text-mist-400">
            {app.data.recipient_email ? <>Will be emailed to <span className="text-mist-100">{app.data.recipient_email}</span>.</>
              : "This job takes applications on its website, so approving gives you the apply link."}
          </p>
        )}
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-white/6 bg-white/2 px-5 py-3">
        <button className="btn-ghost py-2" disabled={!editId} onClick={() => editId && navigate(`/drafts?open=${editId}`)}>
          <PenLine className="size-4" /> Edit first
        </button>
        <div className="flex gap-2">
          <button className="btn-reject" disabled={decide.isPending} onClick={() => decide.mutate("rejected")}>
            {decide.isPending && decide.variables === "rejected" ? <Spinner /> : <X className="size-4" />} Reject
          </button>
          <button className="btn-approve" disabled={decide.isPending} onClick={() => decide.mutate("approved")}>
            {decide.isPending && decide.variables === "approved" ? <Spinner /> : <Check className="size-4" />} Approve
          </button>
        </div>
      </div>
    </motion.article>
  );
}

export function Approvals() {
  const uid = useUserId();
  const navigate = useNavigate();
  const q = useQuery({ queryKey: ["approvals", uid], queryFn: () => api.approvals(uid) });
  return (
    <div>
      <PageHeader eyebrow="Human in the loop" title="Approvals"
        subtitle={<span className="inline-flex flex-wrap items-center gap-1.5"><ShieldCheck className="size-4 text-mint-400" /> Nothing is sent until you approve it, and rejecting never sends anything. Items from one request are applied together once you've decided all of them.</span>} />
      {q.isLoading && <div className="space-y-4"><Skeleton className="h-64" /><Skeleton className="h-64" /></div>}
      {q.data?.length === 0 && (
        <EmptyState icon={<Inbox className="size-6" />} title="You're all caught up"
          action={<button className="btn-primary" onClick={() => navigate("/ask", { state: { prompt: "Prepare tailored resumes and application emails for the top 3" } })}>Prepare applications</button>}>
          When the crew prepares an application or a follow-up, it waits here for you.
        </EmptyState>
      )}
      <div className="space-y-5">
        <AnimatePresence mode="popLayout">
          {q.data?.map((a) => <ApprovalCard key={a.id} a={a} />)}
        </AnimatePresence>
      </div>
    </div>
  );
}
