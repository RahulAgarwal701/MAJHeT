import { useMemo, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, motion } from "motion/react";
import { Briefcase, ExternalLink, MapPin, Mic, Plus, Radar, Search, Send, Target, X } from "lucide-react";
import { api } from "../api/client";
import type { Analysis, Job } from "../api/types";
import { useUserId } from "../lib/auth";
import { useToast } from "../lib/toast";
import { EmptyState, FitRing, PageHeader, Skeleton, Spinner, item } from "../components/ui";

type Row = { job: Job; fit?: Analysis };
const FILTERS = [
  { key: "all", label: "All" },
  { key: "great", label: "Great fit (75+)" },
  { key: "good", label: "Good (55+)" },
  { key: "unscored", label: "Not analysed" },
] as const;

function AddJob({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [form, setForm] = useState({ title: "", company: "", location: "", url: "", description: "" });
  const add = useMutation({
    mutationFn: () => api.addJob({ ...form, location: form.location || undefined, url: form.url || undefined }),
    onSuccess: (j) => { toast(`Added job #${j.id}.`); qc.invalidateQueries({ queryKey: ["jobs-added"] }); onClose(); },
    onError: (e) => toast(e instanceof Error ? e.message : "Couldn't add the job", "error"),
  });
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [k]: e.target.value }));
  function submit(e: FormEvent) { e.preventDefault(); add.mutate(); }
  return (
    <motion.div className="fixed inset-0 z-40 grid place-items-center bg-ink-950/70 p-4 backdrop-blur-sm" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose}>
      <motion.form onSubmit={submit} onClick={(e) => e.stopPropagation()} initial={{ scale: 0.96, y: 10 }} animate={{ scale: 1, y: 0 }}
        className="glass w-full max-w-lg space-y-3 p-6" role="dialog" aria-label="Add a job">
        <div className="flex items-center justify-between"><h2 className="text-lg font-semibold">Add a job by hand</h2>
          <button type="button" onClick={onClose} aria-label="Close" className="rounded-lg p-1.5 text-mist-400 hover:bg-white/5"><X className="size-4" /></button></div>
        <div className="grid gap-3 sm:grid-cols-2">
          <div><label className="label" htmlFor="j-title">Title</label><input id="j-title" className="input" required value={form.title} onChange={set("title")} /></div>
          <div><label className="label" htmlFor="j-company">Company</label><input id="j-company" className="input" required value={form.company} onChange={set("company")} /></div>
          <div><label className="label" htmlFor="j-loc">Location</label><input id="j-loc" className="input" value={form.location} onChange={set("location")} /></div>
          <div><label className="label" htmlFor="j-url">Link</label><input id="j-url" type="url" className="input" value={form.url} onChange={set("url")} /></div>
        </div>
        <div><label className="label" htmlFor="j-desc">Job description</label>
          <textarea id="j-desc" className="input min-h-36" required minLength={20} value={form.description} onChange={set("description")} placeholder="Paste the full job description" /></div>
        <button className="btn-primary w-full" disabled={add.isPending}>{add.isPending ? <Spinner /> : "Add job"}</button>
      </motion.form>
    </motion.div>
  );
}

export function Jobs() {
  const uid = useUserId();
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<(typeof FILTERS)[number]["key"]>("all");
  const [adding, setAdding] = useState(false);
  const analyses = useQuery({ queryKey: ["analyses", uid], queryFn: () => api.analyses(uid) });
  const fit = useMemo(() => {
    const m = new Map<number, Analysis>();
    for (const a of analyses.data ?? []) if (!m.has(a.job_id)) m.set(a.job_id, a);
    return m;
  }, [analyses.data]);
  const ids = [...fit.keys()];
  const analysed = useQuery({ queryKey: ["jobs-analysed", ids.join(",")], queryFn: () => api.jobs({ ids }), enabled: ids.length > 0 });
  const added = useQuery({ queryKey: ["jobs-added"], queryFn: () => api.jobs({ source: "manual,pasted", limit: 100 }) });

  const rows: Row[] = useMemo(() => {
    const seen = new Set<number>();
    const all = [...(analysed.data ?? []), ...(added.data ?? [])].filter((j) => !seen.has(j.id) && (seen.add(j.id), true));
    return all.map((job) => ({ job, fit: fit.get(job.id) }))
      .sort((a, b) => (b.fit?.fit_score ?? -1) - (a.fit?.fit_score ?? -1));
  }, [analysed.data, added.data, fit]);

  const shown = rows.filter(({ job, fit: f }) => {
    const q = query.toLowerCase();
    if (q && !`${job.title} ${job.company} ${job.location ?? ""}`.toLowerCase().includes(q)) return false;
    if (filter === "great") return (f?.fit_score ?? 0) >= 75;
    if (filter === "good") return (f?.fit_score ?? 0) >= 55;
    if (filter === "unscored") return !f;
    return true;
  });
  const go = (prompt: string) => navigate("/ask", { state: { prompt, autorun: true } });
  const loading = analyses.isLoading || added.isLoading || (ids.length > 0 && analysed.isLoading);

  return (
    <div>
      <PageHeader eyebrow="Opportunities" title="Jobs"
        subtitle="Jobs your crew analysed, ranked by how well they fit your resume, plus any you added."
        actions={<>
          <button className="btn-ghost" onClick={() => setAdding(true)}><Plus className="size-4" /> Add job</button>
          <button className="btn-primary" onClick={() => go("Find jobs matching my profile and analyze their job descriptions")}><Radar className="size-4" /> Find new jobs</button>
        </>} />
      <div className="mb-5 flex flex-wrap items-center gap-3">
        <div className="relative min-w-60 flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-mist-400" />
          <input className="input pl-10" placeholder="Search title, company or city" value={query} onChange={(e) => setQuery(e.target.value)} aria-label="Search jobs" />
        </div>
        <div className="flex flex-wrap gap-1.5">
          {FILTERS.map((f) => (
            <button key={f.key} onClick={() => setFilter(f.key)} aria-pressed={filter === f.key}
              className={`rounded-full px-3 py-1.5 text-xs font-semibold ring-1 transition ${filter === f.key ? "bg-brand-500/25 text-white ring-brand-400/40" : "text-mist-400 ring-white/10 hover:text-white"}`}>{f.label}</button>
          ))}
        </div>
      </div>

      {loading && <div className="grid gap-4 md:grid-cols-2"><Skeleton className="h-44" /><Skeleton className="h-44" /><Skeleton className="h-44" /><Skeleton className="h-44" /></div>}
      {!loading && rows.length === 0 && (
        <EmptyState icon={<Briefcase className="size-6" />} title="No jobs yet"
          action={<button className="btn-primary" onClick={() => go("Find jobs matching my profile and analyze their job descriptions")}><Radar className="size-4" /> Find jobs for me</button>}>
          The crew searches career pages at product companies and ranks what it finds against your resume.
        </EmptyState>
      )}
      {!loading && rows.length > 0 && shown.length === 0 && <p className="text-sm text-mist-400">No jobs match these filters.</p>}

      <motion.div className="grid gap-4 md:grid-cols-2" initial="hidden" animate="show" variants={{ hidden: {}, show: { transition: { staggerChildren: 0.04 } } }}>
        {shown.map(({ job, fit: f }) => (
          <motion.article key={job.id} variants={item} className="glass glass-hover flex flex-col p-5">
            <div className="flex items-start gap-4">
              {f ? <FitRing score={f.fit_score} /> : (
                <div className="grid size-14 shrink-0 place-items-center rounded-full border border-dashed border-white/15 text-[10px] text-mist-400">not<br />scored</div>
              )}
              <div className="min-w-0 flex-1">
                <h3 className="font-semibold leading-snug [overflow-wrap:anywhere]">
                  {job.url ? <a href={job.url} target="_blank" rel="noopener noreferrer" className="hover:text-brand-300">{job.title} <ExternalLink className="inline size-3.5 opacity-60" /></a> : job.title}
                </h3>
                <p className="text-sm text-mist-300">{job.company}</p>
                <p className="mt-0.5 flex items-center gap-1 text-xs text-mist-400">
                  {job.location && <><MapPin className="size-3" /> <span className="truncate">{job.location}</span> ·</>} {job.source} · #{job.id}
                </p>
              </div>
            </div>
            {f && (
              <div className="mt-4 space-y-2 text-xs">
                {f.matched_skills.length > 0 && <div className="flex flex-wrap gap-1">{f.matched_skills.slice(0, 6).map((s) => <span key={s} className="chip border-mint-400/25 text-mint-300">{s}</span>)}</div>}
                {f.missing_skills.length > 0 && <div className="flex flex-wrap gap-1">{f.missing_skills.slice(0, 6).map((s) => <span key={s} className="chip border-amber-glow/25 text-amber-glow">needs {s}</span>)}</div>}
              </div>
            )}
            <div className="mt-auto flex flex-wrap gap-2 pt-4">
              {f ? (
                <button className="btn-primary py-2" onClick={() => go(`Apply to job ${job.id}`)}><Send className="size-4" /> Prepare application</button>
              ) : (
                <button className="btn-primary py-2" onClick={() => go(`Analyze job ${job.id}`)}><Target className="size-4" /> Analyze fit</button>
              )}
              <button className="btn-ghost py-2" onClick={() => go(`Interview prep for job ${job.id}`)}><Mic className="size-4" /> Interview prep</button>
            </div>
          </motion.article>
        ))}
      </motion.div>
      <AnimatePresence>{adding && <AddJob onClose={() => setAdding(false)} />}</AnimatePresence>
    </div>
  );
}
