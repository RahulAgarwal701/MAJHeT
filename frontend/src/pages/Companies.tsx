import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { motion } from "motion/react";
import { Building2, ExternalLink, Globe, Mail, MapPin, Radar, Search, Sparkles } from "lucide-react";
import { api } from "../api/client";
import type { Company } from "../api/types";
import { initials, timeAgo } from "../lib/format";
import { EmptyState, ErrorNote, PageHeader, Skeleton, item } from "../components/ui";

const GRADIENTS = ["from-brand-500 to-violet-500", "from-mint-500 to-cyan-500", "from-amber-glow to-rose-glow",
  "from-sky-500 to-brand-500", "from-fuchsia-500 to-brand-400", "from-emerald-500 to-lime-400"];

function CompanyCard({ c, i }: { c: Company; i: number }) {
  const navigate = useNavigate();
  const remote = c.platform === "remotive";
  return (
    <motion.article variants={item} className="glass glass-hover flex flex-col p-5">
      <div className="flex items-start gap-3">
        <span className={`grid size-12 shrink-0 place-items-center rounded-2xl bg-gradient-to-br ${GRADIENTS[i % GRADIENTS.length]} font-display text-lg font-bold text-white shadow-lg`}>
          {remote ? <Globe className="size-5" /> : initials(c.name)}
        </span>
        <div className="min-w-0 flex-1">
          <h3 className="truncate font-semibold">{remote ? "Remote companies (via Remotive)" : c.name}</h3>
          <p className="text-xs capitalize text-mist-400">{c.platform} careers · {c.last_fetched ? `checked ${timeAgo(c.last_fetched)}` : "not checked yet"}</p>
        </div>
        {c.roles_for_you > 0 && (
          <span className="rounded-full bg-mint-500/15 px-2.5 py-1 text-xs font-bold text-mint-300 ring-1 ring-mint-400/30">{c.roles_for_you} for you</span>
        )}
      </div>
      <div className="mt-4 grid grid-cols-3 gap-2 text-center">
        {[["Open roles", c.open_roles], ["In India", c.india_roles], ["Tech roles", c.tech_roles]].map(([label, n]) => (
          <div key={label as string} className="rounded-xl bg-white/4 py-2">
            <p className="font-display text-lg font-bold">{n}</p>
            <p className="text-[11px] text-mist-400">{label}</p>
          </div>
        ))}
      </div>
      {c.top_roles_for_you.length > 0 && (
        <ul className="mt-4 space-y-1.5">
          {c.top_roles_for_you.map((r) => (
            <li key={r.job_id} className="flex items-center gap-2 text-sm">
              <Sparkles className="size-3.5 shrink-0 text-brand-300" />
              {r.url ? <a href={r.url} target="_blank" rel="noopener noreferrer" className="truncate hover:text-brand-300">{r.title}</a> : <span className="truncate">{r.title}</span>}
              {r.location && <span className="ml-auto flex shrink-0 items-center gap-1 text-xs text-mist-400"><MapPin className="size-3" />{r.location.slice(0, 18)}</span>}
            </li>
          ))}
        </ul>
      )}
      {c.apply_by_email.length > 0 && (
        <p className="mt-3 flex items-center gap-1.5 text-xs text-mist-300"><Mail className="size-3.5 text-mint-400" /> Accepts email applications for some roles</p>
      )}
      {c.status === "error" && <p className="mt-3 text-xs text-rose-glow">Last check failed; it will retry automatically.</p>}
      <div className="mt-auto flex flex-wrap gap-2 pt-4">
        <a href={c.careers_url} target="_blank" rel="noopener noreferrer" className="btn-ghost py-2 text-xs">Careers page <ExternalLink className="size-3.5" /></a>
        {!remote && (
          <button className="btn-primary py-2 text-xs" onClick={() => navigate("/ask", { state: { prompt: `Find jobs at ${c.name} and analyze their job descriptions`, autorun: true } })}>
            <Radar className="size-3.5" /> Find my roles here
          </button>
        )}
      </div>
    </motion.article>
  );
}

export function Companies() {
  const [q, setQ] = useState("");
  const [onlyForYou, setOnlyForYou] = useState(false);
  const companies = useQuery({ queryKey: ["companies"], queryFn: api.companies, staleTime: 60_000 });
  const list = (companies.data ?? []).filter((c) =>
    (!q || c.name.toLowerCase().includes(q.toLowerCase())) && (!onlyForYou || c.roles_for_you > 0));
  const total = companies.data?.reduce((n, c) => n + c.roles_for_you, 0) ?? 0;

  return (
    <div>
      <PageHeader eyebrow="Network" title="Companies you can reach"
        subtitle={<>The career pages your crew watches. {total > 0 && <span className="text-mint-300">{total} roles match your profile right now.</span>} Add more in <code className="mono text-mist-300">.env</code> (GREENHOUSE_BOARDS / LEVER_COMPANIES).</>} />
      <div className="mb-5 flex flex-wrap items-center gap-3">
        <div className="relative min-w-60 flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-mist-400" />
          <input className="input pl-10" placeholder="Search companies" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search companies" />
        </div>
        <label className="flex cursor-pointer items-center gap-2 text-sm text-mist-300">
          <input type="checkbox" checked={onlyForYou} onChange={(e) => setOnlyForYou(e.target.checked)} className="size-4 accent-brand-500" />
          Only companies with roles for me
        </label>
      </div>
      {companies.error && <ErrorNote error={companies.error} />}
      {companies.isLoading && <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{[0, 1, 2, 3, 4, 5].map((i) => <Skeleton key={i} className="h-64" />)}</div>}
      {companies.data && list.length === 0 && (
        <EmptyState icon={<Building2 className="size-6" />} title="No companies match">Try clearing the filters.</EmptyState>
      )}
      <motion.div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3" initial="hidden" animate="show"
        variants={{ hidden: {}, show: { transition: { staggerChildren: 0.04 } } }}>
        {list.map((c, i) => <CompanyCard key={c.key} c={c} i={i} />)}
      </motion.div>
    </div>
  );
}
