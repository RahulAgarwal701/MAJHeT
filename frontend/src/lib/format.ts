export const humanize = (s: string) => s.replace(/_/g, " ");

export function timeAgo(iso: string | null | undefined, now = Date.now()): string {
  if (!iso) return "";
  const diff = Math.max(0, now - new Date(iso).getTime()) / 1000;
  if (diff < 60) return "just now";
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  if (diff < 86400 * 30) return `${Math.floor(diff / 86400)}d ago`;
  return new Date(iso).toLocaleDateString();
}

export const csv = (v: string) => v.split(",").map((s) => s.trim()).filter(Boolean);

export function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  return ((parts[0]?.[0] ?? "") + (parts[1]?.[0] ?? "")).toUpperCase() || "?";
}

/** Score 0-100 to a tone used for colours. */
export function fitTone(score: number): "great" | "good" | "fair" | "low" {
  if (score >= 75) return "great";
  if (score >= 55) return "good";
  if (score >= 35) return "fair";
  return "low";
}

const ACTIONS: Record<string, string> = {
  "auth.login": "Signed in",
  "auth.registered": "Created account",
  "profile.saved": "Saved profile",
  "profile.updated": "Updated profile",
  "resume.uploaded": "Uploaded resume",
  "approval.requested": "Asked for your approval",
  "approval.approved": "You approved an item",
  "approval.rejected": "You rejected an item",
  "submit_application.executed": "Application processed",
  "send_follow_up.executed": "Follow-up processed",
  "document.edited": "Edited a draft",
  "document.approved": "Approved a draft",
  "document.rejected": "Rejected a draft",
  "application.updated": "Updated an application",
  "interview.answer_evaluated": "Scored a practice answer",
};

export function describeAction(action: string): string {
  if (ACTIONS[action]) return ACTIONS[action];
  if (action.startsWith("agent.")) return `Ran ${humanize(action.slice(6))}`;
  return humanize(action);
}
