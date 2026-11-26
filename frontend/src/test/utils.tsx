import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { vi } from "vitest";
import { AuthProvider } from "../lib/auth";
import { ToastProvider } from "../lib/toast";
import { AppRoutes } from "../App";

type Handler = (url: string, init: RequestInit) => { status?: number; body?: unknown } | undefined;

/** Fake backend: routes "METHOD /path" (without /api) to handlers; records calls. */
export function mockApi(routes: Record<string, unknown | Handler>) {
  const calls: { method: string; path: string; body?: unknown }[] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = String(input).replace(/^\/api/, "");
    const method = (init.method ?? "GET").toUpperCase();
    const path = url.split("?")[0];
    const body = typeof init.body === "string" ? JSON.parse(init.body) : init.body;
    calls.push({ method, path: url, body });
    const key = Object.keys(routes).find((k) => {
      const [m, p] = k.split(" ");
      return m === method && new RegExp(`^${p.replace(/:\w+/g, "[^/]+")}$`).test(path);
    });
    let res: { status?: number; body?: unknown } = { status: 404, body: { detail: `no mock for ${method} ${url}` } };
    if (key) {
      const h = routes[key];
      res = typeof h === "function" ? ((h as Handler)(url, init) ?? { status: 200, body: null }) : { status: 200, body: h };
    }
    return new Response(res.body === undefined || res.body === null ? "" : JSON.stringify(res.body), { status: res.status ?? 200 });
  });
  vi.stubGlobal("fetch", fetchMock);
  return calls;
}

export function renderApp(path = "/") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <AuthProvider><ToastProvider><AppRoutes /></ToastProvider></AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

export const USER = { id: 7, full_name: "Priya Sharma", email: "priya@example.com", created_at: "2026-11-27T00:00:00Z" };
export const EMPTY_STATS = {
  applications: {}, applications_total: 0, pending_approvals: 0, drafts_to_review: 0, runs: 0, jobs_analysed: 0,
  average_fit: null, best_fit: null, fit_distribution: [], top_gaps: [], recent_activity: [],
};
export const BASE = {
  "GET /auth/me": USER,
  "GET /users/7/approvals": [],
  "GET /users/7/email-settings": { mode: "dry_run", redirect_to: null, smtp_configured: false },
  "GET /users/7/stats": EMPTY_STATS,
};
