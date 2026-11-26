import { useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { AnimatePresence, motion } from "motion/react";
import {
  ArrowRight, Bot, Briefcase, Building2, Eye, EyeOff, FileText, Lock, Mail, Mic, Radar, ShieldCheck, UserRound,
} from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../lib/auth";
import { Backdrop } from "../components/Backdrop";
import { Spinner } from "../components/ui";

const AGENTS = [
  { icon: Radar, label: "Job Discovery", angle: 0 },
  { icon: FileText, label: "Resume", angle: 72 },
  { icon: Bot, label: "JD Analyzer", angle: 144 },
  { icon: Mic, label: "Interview", angle: 216 },
  { icon: Mail, label: "Application", angle: 288 },
];

function CrewOrbit() {
  return (
    <div className="relative mx-auto mt-10 aspect-square w-full max-w-[19rem]" aria-hidden>
      <div className="absolute inset-0 rounded-full border border-white/8" />
      <div className="absolute inset-10 rounded-full border border-white/6" />
      <div className="absolute inset-0 animate-sweep rounded-full bg-[conic-gradient(from_0deg,rgba(127,150,255,0.25),transparent_30%)]" />
      <motion.div className="absolute inset-0" animate={{ rotate: 360 }} transition={{ duration: 60, repeat: Infinity, ease: "linear" }}>
        {AGENTS.map(({ icon: Icon, label, angle }) => (
          <div key={label} className="absolute left-1/2 top-1/2" style={{ transform: `rotate(${angle}deg) translate(135px) rotate(-${angle}deg)` }}>
            <motion.div animate={{ rotate: -360 }} transition={{ duration: 60, repeat: Infinity, ease: "linear" }}
              className="glass -translate-x-1/2 -translate-y-1/2 flex items-center gap-2 px-3 py-2 text-xs font-semibold whitespace-nowrap">
              <Icon className="size-4 text-brand-300" /> {label}
            </motion.div>
          </div>
        ))}
      </motion.div>
      <div className="absolute left-1/2 top-1/2 grid size-24 -translate-x-1/2 -translate-y-1/2 place-items-center rounded-3xl bg-gradient-to-br from-brand-500 to-mint-500 shadow-2xl shadow-brand-600/40">
        <Briefcase className="size-10 text-white" />
      </div>
    </div>
  );
}

export function Login({ mode }: { mode: "login" | "register" }) {
  const { user, setUser } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const isRegister = mode === "register";
  const from = (location.state as { from?: string } | null)?.from ?? "/";
  // Where to go once signed in. New accounts go to setup first.
  const [target, setTarget] = useState<{ to: string; state?: unknown } | null>(null);

  if (user) return <Navigate to={target?.to ?? from} state={target?.state} replace />;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (isRegister && password.length < 8) return setError("Use at least 8 characters for your password.");
    setBusy(true);
    try {
      const u = isRegister ? await api.register(name.trim(), email.trim(), password) : await api.login(email.trim(), password);
      setTarget(isRegister ? { to: "/profile", state: { welcome: true } } : { to: from });
      setUser(u);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-dvh lg:grid-cols-[1.1fr_1fr]">
      <Backdrop />
      <section className="relative hidden flex-col justify-center overflow-hidden px-12 py-16 lg:flex">
        <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.6 }}>
          <span className="chip border-brand-400/30 text-brand-300"><ShieldCheck className="size-3.5" /> Nothing is sent without your approval</span>
          <h1 className="mt-5 text-5xl font-bold leading-[1.05]">
            Your AI crew for the<br />
            <span className="bg-gradient-to-r from-brand-300 via-brand-400 to-mint-400 bg-clip-text text-transparent">whole job hunt.</span>
          </h1>
          <p className="mt-4 max-w-lg text-mist-300">
            Five agents find openings at top product companies, rank them against your resume, close your skill gaps,
            tailor every application and get you interview-ready.
          </p>
          <div className="mt-6 flex flex-wrap gap-2 text-xs">
            {["Razorpay", "Groww", "Meesho", "Paytm", "CRED", "Databricks", "Rubrik"].map((c) => (
              <span key={c} className="chip"><Building2 className="size-3" /> {c}</span>
            ))}
          </div>
        </motion.div>
        <CrewOrbit />
      </section>

      <section className="flex items-center justify-center px-4 py-10 sm:px-8">
        <motion.div initial={{ opacity: 0, scale: 0.97 }} animate={{ opacity: 1, scale: 1 }} transition={{ duration: 0.4 }}
          className="glass w-full max-w-md p-7 sm:p-9">
          <div className="mb-7 flex items-center gap-2.5">
            <span className="grid size-10 place-items-center rounded-xl bg-gradient-to-br from-brand-500 to-mint-500"><Briefcase className="size-5 text-white" /></span>
            <div>
              <p className="font-display text-xl font-bold leading-none">MAJHeT</p>
              <p className="text-xs text-mist-400">Multi-Agent Job Helper</p>
            </div>
          </div>
          <h2 className="text-2xl font-bold">{isRegister ? "Create your account" : "Welcome back"}</h2>
          <p className="mt-1 text-sm text-mist-400">
            {isRegister ? "Set up once, then let the crew do the legwork." : "Log in to see what your crew found."}
          </p>

          <form onSubmit={submit} className="mt-6 space-y-4" noValidate>
            <AnimatePresence initial={false}>
              {isRegister && (
                <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} exit={{ opacity: 0, height: 0 }}>
                  <label className="label" htmlFor="name">Full name</label>
                  <div className="relative">
                    <UserRound className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-mist-400" />
                    <input id="name" className="input pl-10" value={name} onChange={(e) => setName(e.target.value)} required autoComplete="name" placeholder="Priya Sharma" />
                  </div>
                </motion.div>
              )}
            </AnimatePresence>
            <div>
              <label className="label" htmlFor="email">Email</label>
              <div className="relative">
                <Mail className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-mist-400" />
                <input id="email" type="email" className="input pl-10" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="email" placeholder="you@example.com" />
              </div>
            </div>
            <div>
              <label className="label" htmlFor="password">Password</label>
              <div className="relative">
                <Lock className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-mist-400" />
                <input id="password" type={show ? "text" : "password"} className="input pl-10 pr-10" value={password}
                  onChange={(e) => setPassword(e.target.value)} required minLength={isRegister ? 8 : 1}
                  autoComplete={isRegister ? "new-password" : "current-password"} placeholder={isRegister ? "At least 8 characters" : "Your password"} />
                <button type="button" onClick={() => setShow((s) => !s)} className="absolute right-2 top-1/2 -translate-y-1/2 rounded-lg p-1.5 text-mist-400 hover:text-white"
                  aria-label={show ? "Hide password" : "Show password"}>
                  {show ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
                </button>
              </div>
            </div>
            {error && <p role="alert" className="rounded-xl bg-rose-glow/10 px-3 py-2 text-sm text-rose-glow ring-1 ring-rose-glow/25">{error}</p>}
            <button type="submit" className="btn-primary w-full py-3" disabled={busy || !email || !password || (isRegister && !name)}>
              {busy ? <Spinner /> : <>{isRegister ? "Create account" : "Log in"} <ArrowRight className="size-4" /></>}
            </button>
          </form>

          <p className="mt-6 text-center text-sm text-mist-400">
            {isRegister ? "Already have an account? " : "New here? "}
            <button className="font-semibold text-brand-300 hover:text-brand-400"
              onClick={() => { setError(null); navigate(isRegister ? "/login" : "/register", { state: location.state }); }}>
              {isRegister ? "Log in" : "Create an account"}
            </button>
          </p>
        </motion.div>
      </section>
    </div>
  );
}
