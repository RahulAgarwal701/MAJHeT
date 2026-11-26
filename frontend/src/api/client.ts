import type {
  Analysis, Application, Approval, Company, Doc, EmailSettings, Evaluation, Job, Profile, ProfileIn,
  Resume, Run, Stats, User,
} from "./types";

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

type Opts = { method?: string; json?: unknown; body?: BodyInit };

export const API_BASE = "/api";

export async function request<T>(path: string, opts: Opts = {}): Promise<T> {
  const headers: Record<string, string> = {};
  let body = opts.body;
  if (opts.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.json);
  }
  const res = await fetch(API_BASE + path, { method: opts.method ?? "GET", headers, body, credentials: "same-origin" });
  const text = await res.text();
  const data = text ? safeJson(text) : null;
  if (!res.ok) {
    let detail = (data as { detail?: unknown } | null)?.detail;
    if (Array.isArray(detail)) detail = detail.map((d: { msg?: string }) => d.msg ?? JSON.stringify(d)).join("; ");
    throw new ApiError(res.status, typeof detail === "string" ? detail : `${res.status} ${res.statusText}`);
  }
  return data as T;
}

function safeJson(text: string): unknown {
  try { return JSON.parse(text); } catch { return { detail: text }; }
}

const u = (id: number, p = "") => `/users/${id}${p}`;

export const api = {
  me: () => request<User>("/auth/me"),
  login: (email: string, password: string) => request<User>("/auth/login", { method: "POST", json: { email, password } }),
  register: (full_name: string, email: string, password: string) =>
    request<User>("/auth/register", { method: "POST", json: { full_name, email, password } }),
  logout: () => request<null>("/auth/logout", { method: "POST" }),

  stats: (id: number) => request<Stats>(u(id, "/stats")),
  emailSettings: (id: number) => request<EmailSettings>(u(id, "/email-settings")),
  profile: (id: number) => request<Profile>(u(id, "/profile")),
  saveProfile: (id: number, body: ProfileIn) => request<Profile>(u(id, "/profile"), { method: "PUT", json: body }),
  resumes: (id: number) => request<Resume[]>(u(id, "/resumes")),
  uploadResume: (id: number, file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<Resume>(u(id, "/resumes"), { method: "POST", body: fd });
  },

  runs: (id: number, limit = 10) => request<Run[]>(u(id, `/runs?limit=${limit}`)),
  command: (id: number, text: string) => request<Run>(u(id, "/commands"), { method: "POST", json: { text } }),
  approvals: (id: number) => request<Approval[]>(u(id, "/approvals")),
  decide: (id: number, approvalId: number, decision: "approved" | "rejected") =>
    request<Run>(u(id, `/approvals/${approvalId}/decision`), { method: "POST", json: { decision } }),

  documents: (id: number, q: { kind?: string; status?: string } = {}) => {
    const p = new URLSearchParams(Object.entries(q).filter(([, v]) => v) as [string, string][]);
    return request<Doc[]>(u(id, `/documents?${p}`));
  },
  document: (id: number, docId: number) => request<Doc>(u(id, `/documents/${docId}`)),
  editDocument: (id: number, docId: number, content: string) =>
    request<Doc>(u(id, `/documents/${docId}`), { method: "PUT", json: { content } }),
  decideDocument: (id: number, docId: number, decision: "approved" | "rejected") =>
    request<Doc>(u(id, `/documents/${docId}/decision`), { method: "POST", json: { decision } }),

  applications: (id: number) => request<Application[]>(u(id, "/applications")),
  application: (id: number, appId: number) => request<Application>(u(id, `/applications/${appId}`)),
  updateApplication: (id: number, appId: number, body: Partial<Pick<Application, "recipient_email" | "notes" | "status">>) =>
    request<Application>(u(id, `/applications/${appId}`), { method: "PATCH", json: body }),

  analyses: (id: number) => request<Analysis[]>(u(id, "/analyses?limit=200")),
  jobs: (q: { ids?: number[]; source?: string; limit?: number }) => {
    const p = new URLSearchParams();
    if (q.ids?.length) p.set("ids", q.ids.join(","));
    if (q.source) p.set("source", q.source);
    p.set("limit", String(q.limit ?? 500));
    return request<Job[]>(`/jobs?${p}`);
  },
  addJob: (body: { title: string; company: string; description: string; location?: string; url?: string }) =>
    request<Job>("/jobs", { method: "POST", json: body }),
  companies: () => request<Company[]>("/companies"),
  evaluate: (id: number, question: string, answer: string) =>
    request<Evaluation>(u(id, "/interview/evaluate"), { method: "POST", json: { question, answer } }),
};
