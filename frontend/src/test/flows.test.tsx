import { describe, expect, it } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { BASE, EMPTY_STATS, mockApi, renderApp, USER } from "./utils";

const RUN = {
  id: "r1", command: "Find jobs matching my profile.", status: "awaiting_approval", plan: { planner: "rules" },
  results: [
    { intent: "find_jobs", agent: "Job Discovery Agent", status: "done", message: "Found 3 matching opening(s).", data: null, proposals: [] },
    { intent: "prepare_application", agent: "Application Agent", status: "done", message: "Prepared 1 application(s).", data: null, proposals: [] },
  ],
  execution: [], summary: "", error: null, created_at: new Date().toISOString(),
  pending_approvals: [{ id: 11 }],
};
const APPROVAL = {
  id: 11, run_id: "r1", target_type: "application", target_id: 5, action: "submit_application",
  summary: "Apply to SDE 1 at Meesho: email it to jobs@meesho.com [dry run: will be saved, not sent]",
  requested_by: "Application Agent", decision: "pending", comment: "", created_at: new Date().toISOString(), decided_at: null,
};
const APP = {
  id: 5, job_id: 3, status: "pending_approval", recipient_email: "jobs@meesho.com", notes: "", email_document_id: 21,
  resume_document_id: 22, submitted_at: null, deliveries: [], updated_at: new Date().toISOString(), title: "SDE 1",
  company: "Meesho", apply_url: "https://jobs.lever.co/meesho/1", email_draft: "Subject: Application for SDE 1\n\nDear Meesho team",
  resume_draft: "# Priya Sharma\n## Skills\nPython",
};

describe("auth flow", () => {
  it("sends signed-out visitors to the login page", async () => {
    mockApi({ "GET /auth/me": () => ({ status: 401, body: { detail: "Please log in" } }) });
    renderApp("/jobs");
    expect(await screen.findByRole("heading", { name: "Welcome back" })).toBeInTheDocument();
  });

  it("logs in and lands on the overview", async () => {
    let signedIn = false;
    const calls = mockApi({
      ...BASE,
      "GET /auth/me": () => (signedIn ? { body: USER } : { status: 401, body: { detail: "Please log in" } }),
      "POST /auth/login": () => { signedIn = true; return { body: USER }; },
    });
    renderApp("/login");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Email"), "priya@example.com");
    await user.type(screen.getByLabelText("Password"), "correct horse");
    await user.click(screen.getByRole("button", { name: /log in/i }));
    expect(await screen.findByText(/your crew is ready/i)).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/auth/login")?.body).toEqual({ email: "priya@example.com", password: "correct horse" });
  });

  it("shows server errors and validates new passwords", async () => {
    mockApi({
      "GET /auth/me": () => ({ status: 401, body: { detail: "x" } }),
      "POST /auth/login": () => ({ status: 401, body: { detail: "Wrong email or password" } }),
    });
    renderApp("/login");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Email"), "p@example.com");
    await user.type(screen.getByLabelText("Password"), "nope");
    await user.click(screen.getByRole("button", { name: /log in/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Wrong email or password");

    await user.click(screen.getByRole("button", { name: "Create an account" }));
    await user.type(await screen.findByLabelText("Full name"), "Priya");
    await user.clear(screen.getByLabelText("Password"));
    await user.type(screen.getByLabelText("Password"), "short");
    await user.click(screen.getByRole("button", { name: /create account/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent("at least 8 characters");
  });
});

describe("signed-in pages", () => {
  it("overview shows numbers from the API and the email-mode badge", async () => {
    mockApi({ ...BASE, "GET /users/7/stats": { ...EMPTY_STATS, pending_approvals: 2, applications_total: 4, jobs_analysed: 9, best_fit: 88.4 } });
    renderApp("/");
    expect(await screen.findByText("88")).toBeInTheDocument();
    expect(screen.getByText("9")).toBeInTheDocument();
    expect(screen.getByText(/Dry run · nothing is sent/)).toBeInTheDocument();
  });

  it("ask runs a command and shows each agent's result", async () => {
    const calls = mockApi({ ...BASE, "GET /users/7/runs": [], "POST /users/7/commands": RUN });
    renderApp("/ask");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Find jobs matching my profile." }));
    await user.click(screen.getByRole("button", { name: /^run/i }));
    expect(await screen.findByText("Found 3 matching opening(s).")).toBeInTheDocument();
    expect(screen.getByText(/waiting for your approval/)).toBeInTheDocument();
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ text: "Find jobs matching my profile." });
  });

  it("approvals show the email and resume, and approving calls the API", async () => {
    let approved = false;
    const calls = mockApi({
      ...BASE,
      "GET /users/7/approvals": () => ({ body: approved ? [] : [APPROVAL] }),
      "GET /users/7/applications/5": APP,
      "POST /users/7/approvals/11/decision": () => {
        approved = true;
        return { body: { ...RUN, status: "completed", pending_approvals: [], execution: [{ approval_id: 11, decision: "approved", status: "approved", reason: "Dry-run mode: saved instead of sending." }] } };
      },
    });
    renderApp("/approvals");
    const card = (await screen.findByText(/Apply to SDE 1 at Meesho/)).closest("article")!;
    expect(await within(card).findByText(/Dear Meesho team/)).toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(within(card).getByRole("tab", { name: /tailored resume/i }));
    expect(within(card).getByText(/## Skills/)).toBeInTheDocument();
    await user.click(within(card).getByRole("button", { name: /approve/i }));
    await waitFor(() => expect(calls.some((c) => c.path === "/users/7/approvals/11/decision" && (c.body as { decision: string }).decision === "approved")).toBe(true));
    expect(await screen.findByText(/You're all caught up/)).toBeInTheDocument();
    expect(await screen.findByText(/Dry-run mode/)).toBeInTheDocument();
  });

  it("companies page lists boards and filters to ones with roles for you", async () => {
    mockApi({
      ...BASE,
      "GET /companies": [
        { key: "greenhouse:razorpay", name: "Razorpay", platform: "greenhouse", careers_url: "https://job-boards.greenhouse.io/razorpay",
          open_roles: 25, india_roles: 20, tech_roles: 8, roles_for_you: 3, apply_by_email: [], last_fetched: null, status: "ok",
          top_roles_for_you: [{ job_id: 1, title: "SDE Intern", location: "Bengaluru", url: "https://x" }] },
        { key: "lever:paytm", name: "Paytm", platform: "lever", careers_url: "https://jobs.lever.co/paytm",
          open_roles: 197, india_roles: 190, tech_roles: 12, roles_for_you: 0, apply_by_email: [], last_fetched: null, status: "ok", top_roles_for_you: [] },
      ],
    });
    renderApp("/companies");
    expect(await screen.findByText("Razorpay")).toBeInTheDocument();
    expect(screen.getByText("Paytm")).toBeInTheDocument();
    expect(screen.getByText("3 for you")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /SDE Intern/ })).toHaveAttribute("rel", expect.stringContaining("noopener"));
    await userEvent.setup().click(screen.getByLabelText(/only companies with roles for me/i));
    expect(screen.queryByText("Paytm")).not.toBeInTheDocument();
  });

  it("logs out from the shell", async () => {
    let signedIn = true;
    mockApi({
      ...BASE,
      "GET /auth/me": () => (signedIn ? { body: USER } : { status: 401, body: { detail: "x" } }),
      "POST /auth/logout": () => { signedIn = false; return { status: 204 }; },
    });
    renderApp("/");
    await screen.findByText(/your crew is ready/i);
    await userEvent.setup().click(screen.getAllByRole("button", { name: "Log out" })[0]);
    expect(await screen.findByRole("heading", { name: "Welcome back" })).toBeInTheDocument();
  });
});

describe("registration", () => {
  it("creates an account and opens profile setup with a welcome note", async () => {
    let signedIn = false;
    mockApi({
      ...BASE,
      "GET /auth/me": () => (signedIn ? { body: USER } : { status: 401, body: { detail: "x" } }),
      "POST /auth/register": () => { signedIn = true; return { status: 201, body: USER }; },
      "GET /users/7/profile": () => ({ status: 404, body: { detail: "Profile not set up yet" } }),
      "GET /users/7/resumes": [],
    });
    renderApp("/register");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Full name"), "Priya Sharma");
    await user.type(screen.getByLabelText("Email"), "priya@example.com");
    await user.type(screen.getByLabelText("Password"), "long enough pw");
    await user.click(screen.getByRole("button", { name: /create account/i }));
    expect(await screen.findByText(/Welcome aboard/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Your career profile" })).toBeInTheDocument();
  });
});

describe("profile", () => {
  it("keeps every chip when several are added quickly, and saves them", async () => {
    let saved: unknown = null;
    mockApi({
      ...BASE,
      "GET /users/7/profile": () => ({ status: 404, body: { detail: "none" } }),
      "GET /users/7/resumes": [],
      "PUT /users/7/profile": (_u: string, init: RequestInit) => { saved = JSON.parse(String(init.body)); return { body: saved }; },
    });
    renderApp("/profile");
    await screen.findByRole("heading", { name: "Your career profile" });
    const chip = (t: string) => screen.getAllByRole("button").find((b) => b.textContent?.trim() === t)!;
    // Click without awaiting re-renders in between (the bug this guards against).
    [chip("AI/ML Engineer"), chip("SDE"), chip("India"), chip("Remote")].forEach((b) => b.click());
    await userEvent.setup().click(screen.getByRole("button", { name: "Save profile" }));
    await waitFor(() => expect(saved).not.toBeNull());
    expect(saved).toMatchObject({ target_roles: ["AI/ML Engineer", "SDE"], preferred_locations: ["India", "Remote"] });
  });
});
