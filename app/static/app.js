// MAJHeT dashboard. Plain JS, no build step.
// Safety: all data (job descriptions come from external sites) is rendered with
// textContent via el(), never innerHTML.
"use strict";

const $ = (sel) => document.querySelector(sel);
const state = { userId: null, examples: [
  "Find jobs matching my profile.",
  "Analyze the job descriptions and find my skill gaps",
  "Tailor my resume for the top 3",
  "Prepare application emails for the top 3",
  "Prepare me for a Google SDE interview.",
  "Track my applications.",
  "Prepare a follow-up email.",
] };

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") node.className = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (k === "dataset") Object.assign(node.dataset, v);
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return node;
}

function toast(msg, isError = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = isError ? "error" : "";
  t.hidden = false;
  clearTimeout(toast._h);
  toast._h = setTimeout(() => (t.hidden = true), isError ? 7000 : 3500);
}

async function api(path, opts = {}) {
  const init = { ...opts, headers: { ...(opts.headers || {}) } };
  if (opts.json !== undefined) {
    init.body = JSON.stringify(opts.json);
    init.headers["Content-Type"] = "application/json";
  }
  const res = await fetch(path, init);
  const text = await res.text();
  const data = text ? JSON.parse(text) : null;
  if (!res.ok) {
    let detail = data && data.detail;
    if (Array.isArray(detail)) detail = detail.map((d) => d.msg || JSON.stringify(d)).join("; ");
    throw new Error(detail || `${res.status} ${res.statusText}`);
  }
  return data;
}
const U = (p = "") => `/users/${state.userId}${p}`;
const status = (s) => el("span", { class: `status ${s}` }, String(s).replace(/_/g, " "));
const when = (iso) => (iso ? new Date(iso).toLocaleString() : "");
const needUser = (box) => {
  if (state.userId) return false;
  box.replaceChildren(el("p", { class: "hint" }, "Create or pick a profile first (Profile tab)."));
  return true;
};

async function withBusy(button, fn) {
  const label = button.textContent;
  button.disabled = true;
  button.textContent = "Working...";
  try { return await fn(); }
  catch (e) { toast(e.message, true); }
  finally { button.disabled = false; button.textContent = label; }
}

// ------------------------------------------------------------------ tabs

function showTab(name) {
  document.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.id === `tab-${name}`));
  try { localStorage.setItem("majhet.tab", name); } catch (_) {}
  loaders[name] && loaders[name]();
}

// ------------------------------------------------------------------ users

async function loadUsers() {
  const users = await api("/users");
  const sel = $("#user-select");
  sel.replaceChildren(...users.map((u) => el("option", { value: u.id }, u.full_name)));
  let saved = null;
  try { saved = Number(localStorage.getItem("majhet.user")); } catch (_) {}
  const pick = users.find((u) => u.id === saved) || users[0];
  state.userId = pick ? pick.id : null;
  if (pick) sel.value = String(pick.id);
  $("#new-user-card").hidden = users.length > 0;
  return users;
}

async function loadEmailMode() {
  if (!state.userId) { $("#email-mode").textContent = ""; return; }
  const s = await api(U("/email-settings"));
  const pill = $("#email-mode");
  pill.className = `pill ${s.mode}`;
  pill.textContent = { dry_run: "Email: dry run (nothing is sent)",
                       redirect: `Email: test mode (to ${s.redirect_to || "your inbox"})`,
                       live: "Email: LIVE (sends to employers)" }[s.mode] || `Email: ${s.mode}`;
}

async function refreshBadge() {
  if (!state.userId) return;
  const pending = await api(U("/approvals"));
  const b = $("#approval-count");
  b.textContent = pending.length;
  b.hidden = pending.length === 0;
}

// ------------------------------------------------------------------ ask

function renderRun(run, container) {
  const results = run.results.map((r) => el("div", { class: "result-line" },
    el("div", {}, status(r.status), " ", el("strong", {}, r.agent)),
    el("div", {}, r.message)));
  const card = el("div", { class: "card" },
    el("div", { class: "row" }, el("h4", {}, run.command), status(run.status)),
    ...results,
    run.execution && run.execution.length ? el("div", { class: "result-line" },
      el("strong", {}, "After your decisions"),
      el("ul", {}, run.execution.map((e) => el("li", {}, `${e.decision}: ${e.reason || e.status}`)))) : null,
    run.error ? el("p", { class: "status failed" }, run.error) : null,
    run.pending_approvals.length ? el("div", { class: "row" },
      el("span", {}, `${run.pending_approvals.length} item(s) need your approval.`),
      el("button", { class: "primary", onclick: () => showTab("approvals") }, "Review approvals")) : null);
  container.replaceChildren(card);
}

async function loadHome() {
  const list = $("#run-list");
  if (needUser(list)) return;
  const runs = await api(U("/runs?limit=10"));
  list.replaceChildren(...(runs.length ? runs.map((r) => el("div", { class: "item clickable",
      onclick: () => renderRun(r, $("#run-result")) },
    el("div", { class: "row" }, el("span", { class: "title" }, r.command), status(r.status)),
    el("div", { class: "meta" }, `${when(r.created_at)} · ${r.results.length} step(s)`))) :
    [el("p", { class: "hint" }, "No runs yet. Try one of the examples above.")]));
}

$("#command-form").addEventListener("submit", (ev) => {
  ev.preventDefault();
  const text = $("#command-text").value.trim();
  if (!state.userId) return toast("Create a profile first (Profile tab).", true);
  if (text.length < 3) return toast("Type what you'd like me to do.", true);
  withBusy($("#command-submit"), async () => {
    $("#run-result").replaceChildren(el("p", { class: "hint" }, "Running. Job searches can take up to a minute..."));
    const run = await api(U("/commands"), { method: "POST", json: { text } });
    renderRun(run, $("#run-result"));
    loadHome(); refreshBadge();
  });
});

// ------------------------------------------------------------------ approvals

async function approvalDetail(a) {
  if (a.target_type === "application") {
    const app = await api(U(`/applications/${a.target_id}`));
    return el("div", { class: "two-col" },
      el("div", {}, el("h4", {}, "Email"),
        el("div", { class: "preview" }, app.email_draft || "No email draft."),
        app.email_document_id ? el("button", { onclick: () => openDraft(app.email_document_id) }, "Edit email") : null),
      el("div", {}, el("h4", {}, "Tailored resume"),
        el("div", { class: "preview" }, app.resume_draft || "No resume draft."),
        app.resume_document_id ? el("button", { onclick: () => openDraft(app.resume_document_id) }, "Edit resume") : null),
      el("p", { class: "hint" }, app.recipient_email ? `Will be emailed to ${app.recipient_email}.`
        : "No application email in the posting: approving gives you the apply link. ",
        app.apply_url ? el("a", { href: app.apply_url, target: "_blank", rel: "noopener noreferrer" }, "Open job posting") : null));
  }
  if (a.target_type === "document") {
    const doc = await api(U(`/documents/${a.target_id}`));
    return el("div", {}, el("div", { class: "preview" }, doc.content),
      el("button", { onclick: () => openDraft(doc.id) }, "Edit"));
  }
  return el("p", { class: "hint" }, `${a.target_type} #${a.target_id}`);
}

async function decide(a, decision, card) {
  const done = await api(U(`/approvals/${a.id}/decision`), { method: "POST", json: { decision } });
  const last = (done.execution || []).find((e) => e.approval_id === a.id);
  toast(last ? `${decision}: ${last.reason || last.status}` : `${decision}. Waiting on the rest of this run.`);
  card.remove();
  refreshBadge(); loadApprovals();
}

async function loadApprovals() {
  const list = $("#approval-list");
  if (needUser(list)) return;
  const pending = await api(U("/approvals"));
  if (!pending.length) {
    list.replaceChildren(el("p", { class: "hint" }, "Nothing is waiting for you."));
    return;
  }
  const cards = [];
  for (const a of pending) {
    const detail = el("div", {}, el("p", { class: "hint" }, "Loading drafts..."));
    const card = el("div", { class: "card" },
      el("div", { class: "row" }, el("strong", {}, a.summary), el("span", { class: "meta" }, `from ${a.requested_by}`)),
      detail);
    const approve = el("button", { class: "ok" }, "Approve");
    const reject = el("button", { class: "bad" }, "Reject");
    approve.addEventListener("click", () => withBusy(approve, () => decide(a, "approved", card)));
    reject.addEventListener("click", () => withBusy(reject, () => decide(a, "rejected", card)));
    card.append(el("div", { class: "row" }, el("span", {}), el("div", { class: "chips" }, reject, approve)));
    cards.push(card);
    approvalDetail(a).then((d) => detail.replaceChildren(d)).catch((e) => detail.replaceChildren(el("p", { class: "hint" }, e.message)));
  }
  list.replaceChildren(...cards);
}

// ------------------------------------------------------------------ drafts

async function loadDrafts(selectId = null) {
  const list = $("#draft-list");
  if (needUser(list)) return;
  const params = new URLSearchParams();
  if ($("#draft-kind").value) params.set("kind", $("#draft-kind").value);
  if ($("#draft-status").value) params.set("status", $("#draft-status").value);
  const docs = await api(U(`/documents?${params}`));
  list.replaceChildren(...(docs.length ? docs.map((d) => el("div", {
      class: `item clickable${d.id === selectId ? " selected" : ""}`, onclick: () => openDraft(d.id) },
    el("div", { class: "row" }, el("span", { class: "title" }, `#${d.id} ${d.kind.replace(/_/g, " ")}`), status(d.status)),
    el("div", { class: "meta" }, `v${d.version} · by ${d.created_by} · ${when(d.created_at)}`))) :
    [el("p", { class: "hint" }, "No drafts match.")]));
}

async function openDraft(id) {
  if (!document.querySelector("#tab-drafts.active")) showTab("drafts");
  state.openDraftId = id;
  const doc = await api(U(`/documents/${id}`));
  const view = $("#draft-view");
  const area = el("textarea", { "aria-label": "Draft text" });
  area.value = doc.content;
  const save = el("button", { class: "primary" }, "Save as new version");
  const approve = el("button", { class: "ok" }, "Approve");
  const reject = el("button", { class: "bad" }, "Reject");
  save.addEventListener("click", () => withBusy(save, async () => {
    const nd = await api(U(`/documents/${doc.id}`), { method: "PUT", json: { content: area.value } });
    toast(`Saved as version ${nd.version}.`);
    loadDrafts(nd.id); openDraft(nd.id);
  }));
  for (const [btn, decision] of [[approve, "approved"], [reject, "rejected"]]) {
    btn.addEventListener("click", () => withBusy(btn, async () => {
      await api(U(`/documents/${doc.id}/decision`), { method: "POST", json: { decision } });
      toast(`Draft ${decision}.`); loadDrafts(doc.id); openDraft(doc.id);
    }));
  }
  const editable = doc.status === "draft";
  area.readOnly = false;
  view.replaceChildren(
    el("div", { class: "row" }, el("h4", {}, `#${doc.id} ${doc.kind.replace(/_/g, " ")} · v${doc.version}`), status(doc.status)),
    area,
    el("div", { class: "row" }, el("span", { class: "hint" },
      editable ? "Edits are saved as a new version; the original is kept." : "Saving creates a new draft version."),
      el("div", { class: "chips" }, save, editable ? reject : null, editable ? approve : null)));
  document.querySelectorAll("#draft-list .item").forEach((n) => n.classList.remove("selected"));
}
$("#draft-kind").addEventListener("change", () => loadDrafts());
$("#draft-status").addEventListener("change", () => loadDrafts());

// ------------------------------------------------------------------ applications

const USER_STATUSES = ["shortlisted", "submitted", "interviewing", "offer", "rejected", "withdrawn"];

async function loadApplications() {
  const body = $("#app-table tbody");
  if (needUser($("#app-empty"))) { $("#app-empty").hidden = false; return; }
  const apps = await api(U("/applications"));
  $("#app-empty").hidden = apps.length > 0;
  body.replaceChildren(...apps.map((a) => {
    const sel = el("select", { "aria-label": "Update status" },
      el("option", { value: "" }, "Update..."), USER_STATUSES.map((s) => el("option", { value: s }, s)));
    sel.addEventListener("change", async () => {
      if (!sel.value) return;
      try { await api(U(`/applications/${a.id}`), { method: "PATCH", json: { status: sel.value } }); toast("Status updated."); loadApplications(); }
      catch (e) { toast(e.message, true); }
    });
    const how = a.recipient_email ? a.recipient_email
      : (a.apply_url ? el("a", { href: a.apply_url, target: "_blank", rel: "noopener noreferrer" }, "Apply on website") : "Website");
    const setEmail = el("button", {}, "Set email");
    setEmail.addEventListener("click", async () => {
      const v = prompt("Email address the posting says to apply to:", a.recipient_email || "");
      if (v === null) return;
      try { await api(U(`/applications/${a.id}`), { method: "PATCH", json: { recipient_email: v.trim() || null } }); toast("Saved."); loadApplications(); }
      catch (e) { toast(e.message, true); }
    });
    const last = (a.deliveries || []).slice(-1)[0];
    return el("tr", {},
      el("td", {}, el("div", { class: "title" }, a.title), el("div", { class: "meta" }, a.company)),
      el("td", {}, status(a.status), last ? el("div", { class: "meta" }, last.error ? `send failed: ${last.error}` : `${last.kind} · ${last.mode}`) : null),
      el("td", {}, how),
      el("td", { class: "meta" }, when(a.updated_at)),
      el("td", {}, el("div", { class: "chips" }, sel, setEmail)));
  }));
}

// ------------------------------------------------------------------ jobs

async function loadJobs() {
  const body = $("#job-table tbody");
  // Show jobs you've analysed (best fit first), then ones you added by hand.
  const analyses = state.userId ? await api(U("/analyses?limit=200")) : [];
  const fit = {};
  for (const a of analyses) if (!(a.job_id in fit)) fit[a.job_id] = a;
  const ids = Object.keys(fit);
  const [analysed, added] = await Promise.all([
    ids.length ? api(`/jobs?limit=500&ids=${ids.join(",")}`) : Promise.resolve([]),
    api("/jobs?limit=100&source=manual,pasted")]);
  const seen = new Set();
  const jobs = [...analysed, ...added].filter((j) => !seen.has(j.id) && seen.add(j.id));
  jobs.sort((x, y) => (fit[y.id]?.fit_score ?? -1) - (fit[x.id]?.fit_score ?? -1));
  if (!jobs.length) {
    body.replaceChildren(el("tr", {}, el("td", { colspan: 5, class: "hint" },
      "No jobs yet. Ask me to \"Find jobs matching my profile\", or add one above.")));
    return;
  }
  body.replaceChildren(...jobs.map((j) => {
    const f = fit[j.id];
    const apply = el("button", {}, "Prepare application");
    apply.addEventListener("click", () => { $("#command-text").value = `Apply to job ${j.id}`; showTab("home"); });
    const analyse = el("button", {}, "Analyze");
    analyse.addEventListener("click", () => { $("#command-text").value = `Analyze job ${j.id}`; showTab("home"); });
    return el("tr", {},
      el("td", {}, f ? el("strong", {}, Math.round(f.fit_score)) : el("span", { class: "meta" }, "-")),
      el("td", {}, el("div", { class: "title" }, j.url ? el("a", { href: j.url, target: "_blank", rel: "noopener noreferrer" }, j.title) : j.title),
        el("div", { class: "meta" }, `#${j.id} · ${j.company}`),
        f && f.missing_skills.length ? el("div", { class: "meta" }, `Missing: ${f.missing_skills.slice(0, 5).join(", ")}`) : null),
      el("td", {}, j.location || ""),
      el("td", { class: "meta" }, j.source),
      el("td", {}, el("div", { class: "chips" }, f ? null : analyse, apply)));
  }));
}

$("#job-form").addEventListener("submit", (ev) => {
  ev.preventDefault();
  const data = Object.fromEntries(new FormData(ev.target).entries());
  for (const k of ["location", "url"]) if (!data[k]) delete data[k];
  withBusy(ev.target.querySelector("button"), async () => {
    const j = await api("/jobs", { method: "POST", json: data });
    toast(`Added job #${j.id}.`); ev.target.reset(); loadJobs();
  });
});

// ------------------------------------------------------------------ interview

$("#eval-form").addEventListener("submit", (ev) => {
  ev.preventDefault();
  if (!state.userId) return toast("Create a profile first.", true);
  const question = $("#eval-question").value.trim(), answer = $("#eval-answer").value.trim();
  if (question.length < 5 || !answer) return toast("Add a question and your answer.", true);
  withBusy(ev.target.querySelector("button"), async () => {
    const r = await api(U("/interview/evaluate"), { method: "POST", json: { question, answer } });
    const list = (title, items) => items.length ? el("div", {}, el("h4", {}, title), el("ul", {}, items.map((i) => el("li", {}, i)))) : null;
    $("#eval-result").replaceChildren(el("div", { class: "card" },
      el("div", { class: "row" }, el("span", { class: "score" }, `${r.score}/10`), el("span", { class: "meta" }, `scored by ${r.evaluator}`)),
      list("Strengths", r.strengths), list("Weak areas", r.weak_areas), list("Tips", r.tips)));
  });
});

// ------------------------------------------------------------------ profile

const csv = (v) => (v || "").split(",").map((s) => s.trim()).filter(Boolean);

async function loadProfile() {
  if (!state.userId) return;
  const f = $("#profile-form");
  try {
    const p = await api(U("/profile"));
    f.target_roles.value = p.target_roles.join(", ");
    f.preferred_locations.value = p.preferred_locations.join(", ");
    f.experience_level.value = p.experience_level;
    f.preferred_skills.value = p.preferred_skills.join(", ");
    f.min_salary.value = p.min_salary ?? "";
    f.prefer.value = (p.company_preferences.prefer || []).join(", ");
    f.avoid.value = (p.company_preferences.avoid || []).join(", ");
    f.querySelectorAll("input[name=job_types]").forEach((c) => (c.checked = p.job_types.includes(c.value)));
  } catch (_) { f.reset(); }
  const resumes = await api(U("/resumes"));
  const primary = resumes.find((r) => r.is_primary);
  $("#resume-info").textContent = primary
    ? `Current resume: ${primary.filename} (uploaded ${when(primary.uploaded_at)}). Skills found: ${(primary.parsed.skills || []).join(", ") || "none"}.`
    : "No resume uploaded yet.";
}

$("#profile-form").addEventListener("submit", (ev) => {
  ev.preventDefault();
  if (!state.userId) return toast("Create a profile first.", true);
  const f = ev.target;
  const body = {
    target_roles: csv(f.target_roles.value), preferred_locations: csv(f.preferred_locations.value),
    experience_level: f.experience_level.value, preferred_skills: csv(f.preferred_skills.value),
    job_types: [...f.querySelectorAll("input[name=job_types]:checked")].map((c) => c.value),
    min_salary: f.min_salary.value ? Number(f.min_salary.value) : null,
    company_preferences: { prefer: csv(f.prefer.value), avoid: csv(f.avoid.value) },
  };
  withBusy(f.querySelector("button"), async () => { await api(U("/profile"), { method: "PUT", json: body }); toast("Profile saved."); });
});

$("#resume-form").addEventListener("submit", (ev) => {
  ev.preventDefault();
  const file = $("#resume-file").files[0];
  if (!state.userId) return toast("Create a profile first.", true);
  if (!file) return toast("Choose a PDF or DOCX file.", true);
  const fd = new FormData();
  fd.append("file", file);
  withBusy(ev.target.querySelector("button"), async () => {
    await api(U("/resumes"), { method: "POST", body: fd });
    toast("Resume uploaded and parsed."); loadProfile();
  });
});

$("#user-form").addEventListener("submit", (ev) => {
  ev.preventDefault();
  const data = Object.fromEntries(new FormData(ev.target).entries());
  if (!data.email) delete data.email;
  withBusy(ev.target.querySelector("button"), async () => {
    const u = await api("/users", { method: "POST", json: data });
    try { localStorage.setItem("majhet.user", u.id); } catch (_) {}
    toast(`Welcome, ${u.full_name}. Now fill in your career profile.`);
    await loadUsers(); onUserChange();
  });
});

$("#user-select").addEventListener("change", (ev) => {
  state.userId = Number(ev.target.value);
  state.openDraftId = null;
  $("#draft-view").replaceChildren(el("p", { class: "hint" }, "Pick a draft to read or edit it."));
  try { localStorage.setItem("majhet.user", state.userId); } catch (_) {}
  onUserChange();
});

// ------------------------------------------------------------------ boot

// Re-read the open draft too, so its status is never stale (e.g. after approving from the Approvals tab).
const refreshDrafts = () => { loadDrafts(state.openDraftId); if (state.openDraftId) openDraft(state.openDraftId).catch(() => {}); };
const loaders = { home: loadHome, approvals: loadApprovals, drafts: refreshDrafts, applications: loadApplications,
                  jobs: loadJobs, profile: loadProfile, interview: () => {} };

function onUserChange() {
  loadEmailMode().catch(() => {});
  refreshBadge().catch(() => {});
  const active = document.querySelector(".tabs button.active").dataset.tab;
  loaders[active]();
}

document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
$("#examples").replaceChildren(...state.examples.map((x) => el("button", { type: "button", class: "chip",
  onclick: () => { $("#command-text").value = x; $("#command-text").focus(); } }, x)));

(async () => {
  try {
    const users = await loadUsers();
    let tab = "home";
    try { tab = localStorage.getItem("majhet.tab") || "home"; } catch (_) {}
    showTab(users.length ? tab : "profile");
    onUserChange();
  } catch (e) { toast(`Can't reach the API: ${e.message}`, true); }
})();
