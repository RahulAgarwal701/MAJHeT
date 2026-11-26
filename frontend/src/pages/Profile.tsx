import { useEffect, useRef, useState, type DragEvent, type FormEvent } from "react";
import { useLocation } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { motion } from "motion/react";
import { CheckCircle2, FileUp, PartyPopper, Plus, X } from "lucide-react";
import { api, ApiError } from "../api/client";
import type { ProfileIn } from "../api/types";
import { useUserId } from "../lib/auth";
import { useToast } from "../lib/toast";
import { timeAgo } from "../lib/format";
import { PageHeader, Spinner } from "../components/ui";

const ROLE_IDEAS = ["AI/ML Engineer", "SDE", "Data Scientist", "AI Agent Engineer", "Backend Engineer", "Data Analyst"];
const CITY_IDEAS = ["India", "Bangalore", "Hyderabad", "Pune", "Remote"];
const SKILL_IDEAS = ["Python", "Java", "SQL", "Machine Learning", "Deep Learning", "LangGraph", "RAG", "FastAPI"];
const EMPTY: ProfileIn = {
  target_roles: [], preferred_locations: [], experience_level: "fresher", preferred_skills: [], job_types: ["internship", "full_time"],
  min_salary: null, salary_currency: "INR", company_preferences: { prefer: ["product-based"], avoid: [], target_companies: [] },
};

type ListUpdate = (update: (prev: string[]) => string[]) => void;

/** Tag list editor. Updates are functional so quick successive clicks never overwrite each other. */
function TagInput({ id, label, values, onChange, ideas }: { id: string; label: string; values: string[]; onChange: ListUpdate; ideas: string[] }) {
  const [draft, setDraft] = useState("");
  const add = (v: string) => { const t = v.trim(); if (t) onChange((prev) => (prev.includes(t) ? prev : [...prev, t])); setDraft(""); };
  return (
    <div>
      <label className="label" htmlFor={id}>{label}</label>
      <div className="input flex min-h-11 flex-wrap items-center gap-1.5 py-1.5">
        {values.map((v) => (
          <span key={v} className="inline-flex items-center gap-1 rounded-lg bg-brand-500/20 px-2 py-0.5 text-xs font-semibold text-brand-300">
            {v}<button type="button" aria-label={`Remove ${v}`} onClick={() => onChange((prev) => prev.filter((x) => x !== v))}><X className="size-3" /></button>
          </span>
        ))}
        <input id={id} className="min-w-28 flex-1 bg-transparent text-sm focus:outline-none" value={draft} placeholder="Type and press Enter"
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" || e.key === ",") { e.preventDefault(); add(draft); } else if (e.key === "Backspace" && !draft) onChange((prev) => prev.slice(0, -1)); }}
          onBlur={() => draft && add(draft)} />
      </div>
      <div className="mt-1.5 flex flex-wrap gap-1">
        {ideas.filter((i) => !values.includes(i)).map((i) => (
          <button type="button" key={i} onClick={() => add(i)} className="chip py-0.5 transition hover:text-white"><Plus className="size-3" />{i}</button>
        ))}
      </div>
    </div>
  );
}

export function Profile() {
  const uid = useUserId();
  const qc = useQueryClient();
  const toast = useToast();
  const location = useLocation();
  const welcome = (location.state as { welcome?: boolean } | null)?.welcome;
  const fileRef = useRef<HTMLInputElement>(null);
  const [form, setForm] = useState<ProfileIn>(EMPTY);
  const [dragging, setDragging] = useState(false);
  const profile = useQuery({
    queryKey: ["profile", uid], retry: false,
    queryFn: async () => { try { return await api.profile(uid); } catch (e) { if (e instanceof ApiError && e.status === 404) return null; throw e; } },
  });
  const resumes = useQuery({ queryKey: ["resumes", uid], queryFn: () => api.resumes(uid) });
  useEffect(() => {
    if (profile.data) {
      const { target_roles, preferred_locations, experience_level, preferred_skills, job_types, min_salary, salary_currency, company_preferences } = profile.data;
      setForm({ target_roles, preferred_locations, experience_level, preferred_skills, job_types, min_salary, salary_currency, company_preferences });
    }
  }, [profile.data]);

  const save = useMutation({
    mutationFn: () => api.saveProfile(uid, form),
    onSuccess: () => { toast("Profile saved. The crew will use it for every search."); qc.invalidateQueries({ queryKey: ["profile", uid] }); qc.invalidateQueries({ queryKey: ["companies"] }); },
    onError: (e) => toast(e instanceof Error ? e.message : "Save failed", "error"),
  });
  const upload = useMutation({
    mutationFn: (f: File) => api.uploadResume(uid, f),
    onSuccess: (r) => { toast(`Resume read. Found ${r.parsed.skills?.length ?? 0} skills.`); qc.invalidateQueries({ queryKey: ["resumes", uid] }); qc.invalidateQueries({ queryKey: ["profile", uid] }); },
    onError: (e) => toast(e instanceof Error ? e.message : "Upload failed", "error"),
  });
  const pick = (f?: File | null) => {
    if (!f) return;
    if (!/\.(pdf|docx)$/i.test(f.name)) return toast("Please choose a PDF or DOCX file.", "error");
    upload.mutate(f);
  };
  const onDrop = (e: DragEvent) => { e.preventDefault(); setDragging(false); pick(e.dataTransfer.files[0]); };
  const primary = resumes.data?.find((r) => r.is_primary);
  const toggleType = (t: string) => setForm((f) => ({ ...f, job_types: f.job_types.includes(t) ? f.job_types.filter((x) => x !== t) : [...f.job_types, t] }));
  function submit(e: FormEvent) { e.preventDefault(); save.mutate(); }

  return (
    <div>
      {welcome && (
        <motion.div initial={{ opacity: 0, y: -8 }} animate={{ opacity: 1, y: 0 }} className="glass mb-5 flex items-center gap-3 border-mint-400/30 p-4">
          <PartyPopper className="size-5 text-mint-300" />
          <p className="text-sm">Welcome aboard! Two quick steps: upload your resume and tell the crew what you're looking for.</p>
        </motion.div>
      )}
      <PageHeader eyebrow="Setup" title="Your career profile" subtitle="The crew uses this for every search, ranking and draft." />
      <div className="grid gap-5 lg:grid-cols-[1fr_1.4fr]">
        <section className="glass p-5">
          <h2 className="mb-1 font-semibold">1. Resume</h2>
          <p className="mb-4 text-sm text-mist-400">PDF or DOCX, up to 5 MB. It stays on your machine.</p>
          <div role="button" tabIndex={0} onClick={() => fileRef.current?.click()} onKeyDown={(e) => e.key === "Enter" && fileRef.current?.click()}
            onDragOver={(e) => { e.preventDefault(); setDragging(true); }} onDragLeave={() => setDragging(false)} onDrop={onDrop}
            className={`grid cursor-pointer place-items-center rounded-2xl border-2 border-dashed p-8 text-center transition ${dragging ? "border-brand-400 bg-brand-500/10" : "border-white/12 hover:border-brand-400/50 hover:bg-white/3"}`}>
            {upload.isPending ? <Spinner className="size-6" /> : <FileUp className="size-8 text-brand-300" />}
            <p className="mt-2 text-sm font-semibold">{upload.isPending ? "Reading your resume..." : "Drop your resume here or click to choose"}</p>
            <input ref={fileRef} type="file" accept=".pdf,.docx" className="hidden" aria-label="Resume file" onChange={(e) => pick(e.target.files?.[0])} />
          </div>
          {primary && (
            <div className="mt-4 rounded-xl bg-white/4 p-3">
              <p className="flex items-center gap-2 text-sm font-semibold"><CheckCircle2 className="size-4 text-mint-400" /> {primary.filename}</p>
              <p className="text-xs text-mist-400">uploaded {timeAgo(primary.uploaded_at)}</p>
              <div className="mt-2 flex flex-wrap gap-1">{(primary.parsed.skills ?? []).map((s) => <span key={s} className="chip">{s}</span>)}</div>
            </div>
          )}
        </section>

        <form onSubmit={submit} className="glass space-y-5 p-5">
          <h2 className="font-semibold">2. What you're looking for</h2>
          <TagInput id="roles" label="Target roles" values={form.target_roles} ideas={ROLE_IDEAS} onChange={(fn) => setForm((f) => ({ ...f, target_roles: fn(f.target_roles) }))} />
          <TagInput id="locations" label="Preferred locations" values={form.preferred_locations} ideas={CITY_IDEAS} onChange={(fn) => setForm((f) => ({ ...f, preferred_locations: fn(f.preferred_locations) }))} />
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="label" htmlFor="level">Experience level</label>
              <select id="level" className="input" value={form.experience_level} onChange={(e) => { const v = e.target.value as ProfileIn["experience_level"]; setForm((f) => ({ ...f, experience_level: v })); }}>
                <option value="fresher">Fresher (0-1 years)</option><option value="junior">Junior (1-3)</option><option value="mid">Mid (3-6)</option><option value="senior">Senior (6+)</option>
              </select>
            </div>
            <div>
              <span className="label">Job types</span>
              <div className="flex gap-2">
                {[["internship", "Internship"], ["full_time", "Full-time"]].map(([k, l]) => (
                  <button type="button" key={k} onClick={() => toggleType(k)} aria-pressed={form.job_types.includes(k)}
                    className={`flex-1 rounded-xl px-3 py-2.5 text-sm font-semibold ring-1 transition ${form.job_types.includes(k) ? "bg-brand-500/25 text-white ring-brand-400/40" : "text-mist-400 ring-white/10"}`}>{l}</button>
                ))}
              </div>
            </div>
          </div>
          <TagInput id="skills" label="Skills you want to use" values={form.preferred_skills} ideas={SKILL_IDEAS} onChange={(fn) => setForm((f) => ({ ...f, preferred_skills: fn(f.preferred_skills) }))} />
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="label" htmlFor="salary">Minimum salary (INR / year)</label>
              <input id="salary" type="number" min={0} className="input" value={form.min_salary ?? ""} placeholder="e.g. 600000"
                onChange={(e) => { const v = e.target.value ? Number(e.target.value) : null; setForm((f) => ({ ...f, min_salary: v })); }} />
            </div>
            <TagInput id="avoid" label="Companies to avoid" values={form.company_preferences.avoid} ideas={[]}
              onChange={(fn) => setForm((f) => ({ ...f, company_preferences: { ...f.company_preferences, avoid: fn(f.company_preferences.avoid) } }))} />
          </div>
          <TagInput id="prefer" label="Prefer companies like" values={form.company_preferences.prefer} ideas={["product-based", "startup", "MNC"]}
            onChange={(fn) => setForm((f) => ({ ...f, company_preferences: { ...f.company_preferences, prefer: fn(f.company_preferences.prefer) } }))} />
          <button className="btn-primary w-full" disabled={save.isPending}>{save.isPending ? <Spinner /> : "Save profile"}</button>
        </form>
      </div>
    </div>
  );
}
