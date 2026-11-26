import type { ReactNode } from "react";
import { motion } from "motion/react";
import clsx from "clsx";
import { Loader2 } from "lucide-react";
import { fitTone, humanize } from "../lib/format";

const STATUS_TONE: Record<string, string> = {
  completed: "mint", approved: "mint", submitted: "mint", done: "mint", offer: "mint", ok: "mint",
  awaiting_approval: "amber", pending_approval: "amber", draft: "amber", needs_input: "amber",
  interviewing: "brand", drafted: "brand", shortlisted: "slate", running: "brand",
  failed: "rose", rejected: "rose", declined_by_user: "rose", error: "rose", withdrawn: "slate",
};
const TONES: Record<string, string> = {
  mint: "bg-mint-500/12 text-mint-300 ring-mint-400/25",
  amber: "bg-amber-glow/10 text-amber-glow ring-amber-glow/25",
  brand: "bg-brand-500/15 text-brand-300 ring-brand-400/25",
  rose: "bg-rose-glow/10 text-rose-glow ring-rose-glow/25",
  slate: "bg-white/5 text-mist-300 ring-white/10",
};

export function StatusBadge({ status, className }: { status: string; className?: string }) {
  const tone = TONES[STATUS_TONE[status] ?? "slate"];
  return (
    <span className={clsx("inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-semibold capitalize ring-1", tone, className)}>
      {humanize(status)}
    </span>
  );
}

const RING: Record<string, string> = { great: "#34dfae", good: "#7f96ff", fair: "#ffc35c", low: "#ff6b8b" };

export function FitRing({ score, size = 56 }: { score: number; size?: number }) {
  const r = (size - 8) / 2;
  const c = 2 * Math.PI * r;
  const color = RING[fitTone(score)];
  return (
    <div className="relative shrink-0" style={{ width: size, height: size }} aria-label={`Fit score ${Math.round(score)} out of 100`}>
      <svg width={size} height={size} className="-rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} stroke="rgba(255,255,255,0.08)" strokeWidth={6} fill="none" />
        <motion.circle cx={size / 2} cy={size / 2} r={r} stroke={color} strokeWidth={6} fill="none" strokeLinecap="round"
          strokeDasharray={c} initial={{ strokeDashoffset: c }} animate={{ strokeDashoffset: c * (1 - score / 100) }}
          transition={{ duration: 1, ease: "easeOut" }} />
      </svg>
      <span className="absolute inset-0 grid place-items-center font-display text-sm font-bold" style={{ color }}>
        {Math.round(score)}
      </span>
    </div>
  );
}

export function PageHeader({ eyebrow, title, subtitle, actions }: { eyebrow?: string; title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        {eyebrow && <p className="mb-1 text-xs font-semibold uppercase tracking-[0.18em] text-brand-300">{eyebrow}</p>}
        <h1 className="text-2xl font-bold sm:text-3xl">{title}</h1>
        {subtitle && <p className="mt-1.5 max-w-2xl text-sm text-mist-400">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

export function EmptyState({ icon, title, children, action }: { icon: ReactNode; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="glass flex flex-col items-center px-6 py-12 text-center">
      <div className="mb-4 grid size-14 place-items-center rounded-2xl bg-brand-500/15 text-brand-300 ring-1 ring-brand-400/20">{icon}</div>
      <h3 className="text-lg font-semibold">{title}</h3>
      {children && <p className="mt-1 max-w-md text-sm text-mist-400">{children}</p>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={clsx("size-4 animate-spin", className)} aria-hidden />;
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={clsx("skeleton", className)} />;
}

export function ErrorNote({ error }: { error: unknown }) {
  return (
    <div className="glass border-rose-glow/30 px-4 py-3 text-sm text-rose-glow" role="alert">
      {error instanceof Error ? error.message : "Something went wrong"}
    </div>
  );
}

export const fadeUp = {
  initial: { opacity: 0, y: 14 },
  animate: { opacity: 1, y: 0 },
  transition: { duration: 0.35, ease: [0.22, 1, 0.36, 1] as const },
};

export function Stagger({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <motion.div className={className} initial="hidden" animate="show"
      variants={{ hidden: {}, show: { transition: { staggerChildren: 0.05 } } }}>
      {children}
    </motion.div>
  );
}

export const item = {
  hidden: { opacity: 0, y: 12 },
  show: { opacity: 1, y: 0, transition: { duration: 0.3, ease: [0.22, 1, 0.36, 1] as const } },
};
