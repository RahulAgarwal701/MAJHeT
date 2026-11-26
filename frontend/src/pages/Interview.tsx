import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation } from "@tanstack/react-query";
import { AnimatePresence, motion } from "motion/react";
import { Lightbulb, Mic, ThumbsUp, TriangleAlert, Wand2 } from "lucide-react";
import { api } from "../api/client";
import type { Evaluation } from "../api/types";
import { useUserId } from "../lib/auth";
import { useToast } from "../lib/toast";
import { PageHeader, Spinner } from "../components/ui";

const QUESTIONS = [
  "Tell me about yourself.",
  "Tell me about a time you solved a hard technical problem.",
  "Describe a time you disagreed with a teammate. What happened?",
  "Explain the bias-variance trade-off.",
  "Design a URL shortener. What are the key components?",
  "Why do you want to work here?",
];

function ScoreDial({ score }: { score: number }) {
  const pct = score / 10;
  const color = score >= 8 ? "#34dfae" : score >= 5 ? "#ffc35c" : "#ff6b8b";
  const r = 52, c = 2 * Math.PI * r;
  return (
    <div className="relative size-36">
      <svg viewBox="0 0 120 120" className="size-36 -rotate-90">
        <circle cx="60" cy="60" r={r} stroke="rgba(255,255,255,0.08)" strokeWidth="10" fill="none" />
        <motion.circle cx="60" cy="60" r={r} stroke={color} strokeWidth="10" fill="none" strokeLinecap="round" strokeDasharray={c}
          initial={{ strokeDashoffset: c }} animate={{ strokeDashoffset: c * (1 - pct) }} transition={{ duration: 1.1, ease: "easeOut" }} />
      </svg>
      <div className="absolute inset-0 grid place-items-center text-center">
        <div><p className="font-display text-4xl font-bold" style={{ color }}>{score}</p><p className="text-xs text-mist-400">out of 10</p></div>
      </div>
    </div>
  );
}

export function Interview() {
  const uid = useUserId();
  const toast = useToast();
  const navigate = useNavigate();
  const [question, setQuestion] = useState(QUESTIONS[1]);
  const [answer, setAnswer] = useState("");
  const [result, setResult] = useState<Evaluation | null>(null);
  const evaluate = useMutation({
    mutationFn: () => api.evaluate(uid, question, answer),
    onSuccess: setResult,
    onError: (e) => toast(e instanceof Error ? e.message : "Failed", "error"),
  });
  const words = answer.trim() ? answer.trim().split(/\s+/).length : 0;
  function submit(e: FormEvent) {
    e.preventDefault();
    if (question.trim().length < 5 || !answer.trim()) return toast("Add a question and your answer.", "error");
    evaluate.mutate();
  }

  return (
    <div>
      <PageHeader eyebrow="Practice" title="Interview room"
        subtitle="Practise out loud, type your answer, and get a score with concrete feedback."
        actions={<button className="btn-ghost" onClick={() => navigate("/ask", { state: { prompt: "Prepare me for a Google SDE interview." } })}><Wand2 className="size-4" /> Generate a prep plan</button>} />
      <div className="grid gap-5 lg:grid-cols-[1.2fr_1fr]">
        <form onSubmit={submit} className="glass space-y-4 p-5">
          <div>
            <label className="label" htmlFor="q">Question</label>
            <input id="q" className="input" value={question} onChange={(e) => setQuestion(e.target.value)} />
            <div className="mt-2 flex flex-wrap gap-1.5">
              {QUESTIONS.map((q) => <button type="button" key={q} onClick={() => setQuestion(q)} className="chip transition hover:border-brand-400/40 hover:text-white">{q}</button>)}
            </div>
          </div>
          <div>
            <div className="flex items-end justify-between"><label className="label" htmlFor="a">Your answer</label>
              <span className={`mb-1.5 text-xs ${words >= 150 && words <= 300 ? "text-mint-300" : "text-mist-400"}`}>{words} words · aim for 150-250</span></div>
            <textarea id="a" className="input min-h-56" value={answer} onChange={(e) => setAnswer(e.target.value)}
              placeholder="Use Situation, Task, Action, Result for behavioural questions. Add a concrete number." />
          </div>
          <button className="btn-primary w-full" disabled={evaluate.isPending}>{evaluate.isPending ? <Spinner /> : <><Mic className="size-4" /> Score my answer</>}</button>
        </form>
        <AnimatePresence mode="wait">
          {result ? (
            <motion.section key="r" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className="glass p-5">
              <div className="flex items-center gap-5">
                <ScoreDial score={result.score} />
                <div><p className="text-lg font-semibold">{result.score >= 8 ? "Strong answer" : result.score >= 5 ? "Good start" : "Needs work"}</p>
                  <p className="text-xs text-mist-400">scored by {result.evaluator === "gemini" ? "Gemini" : "built-in rules"}</p></div>
              </div>
              {[
                { title: "Strengths", items: result.strengths, icon: ThumbsUp, cls: "text-mint-300" },
                { title: "Weak areas", items: result.weak_areas, icon: TriangleAlert, cls: "text-amber-glow" },
                { title: "Tips", items: result.tips, icon: Lightbulb, cls: "text-brand-300" },
              ].filter((b) => b.items.length).map(({ title, items, icon: Icon, cls }) => (
                <div key={title} className="mt-5">
                  <h3 className={`mb-2 flex items-center gap-1.5 text-sm font-semibold ${cls}`}><Icon className="size-4" /> {title}</h3>
                  <ul className="space-y-1.5 text-sm text-mist-300">{items.map((t) => <li key={t} className="flex gap-2"><span className="mt-2 size-1 shrink-0 rounded-full bg-current" />{t}</li>)}</ul>
                </div>
              ))}
            </motion.section>
          ) : (
            <motion.section key="e" initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="glass grid place-items-center p-8 text-center">
              <div><Mic className="mx-auto size-10 text-brand-300" /><p className="mt-3 font-semibold">Your feedback appears here</p>
                <p className="mt-1 text-sm text-mist-400">Pick a question, answer it, and press score.</p></div>
            </motion.section>
          )}
        </AnimatePresence>
      </div>
    </div>
  );
}
