/** Ambient, job-themed background: a soft grid, glowing orbs and a slow radar sweep. */
export function Backdrop() {
  return (
    <div aria-hidden className="pointer-events-none fixed inset-0 -z-10 overflow-hidden">
      <div className="absolute inset-0 bg-[radial-gradient(1200px_600px_at_15%_-10%,rgba(91,116,255,0.22),transparent),radial-gradient(900px_500px_at_100%_10%,rgba(20,196,147,0.12),transparent)]" />
      <div className="grid-bg absolute inset-0" />
      <div className="absolute -left-32 top-1/3 size-96 animate-float rounded-full bg-brand-500/10 blur-3xl" />
      <div className="absolute -right-24 bottom-0 size-[28rem] animate-float rounded-full bg-mint-500/8 blur-3xl [animation-delay:-4s]" />
      <div className="absolute right-[8%] top-[12%] hidden size-72 opacity-40 lg:block">
        <div className="absolute inset-0 rounded-full border border-brand-400/15" />
        <div className="absolute inset-8 rounded-full border border-brand-400/10" />
        <div className="absolute inset-16 rounded-full border border-brand-400/10" />
        <div className="absolute inset-0 animate-sweep rounded-full bg-[conic-gradient(from_0deg,rgba(127,150,255,0.28),transparent_25%)]" />
      </div>
    </div>
  );
}
