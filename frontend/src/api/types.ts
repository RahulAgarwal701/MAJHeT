export interface User { id: number; full_name: string; email: string | null; created_at: string }

export interface CompanyPreferences { prefer: string[]; avoid: string[]; target_companies: string[] }
export interface Profile {
  id: number; user_id: number; target_roles: string[]; preferred_locations: string[];
  experience_level: "fresher" | "junior" | "mid" | "senior"; preferred_skills: string[];
  job_types: string[]; min_salary: number | null; salary_currency: string;
  company_preferences: CompanyPreferences; resume_skills: string[]; updated_at: string;
}
export type ProfileIn = Omit<Profile, "id" | "user_id" | "resume_skills" | "updated_at">;

export interface Resume {
  id: number; filename: string; content_type: string; is_primary: boolean; uploaded_at: string;
  parsed: { name?: string | null; skills?: string[]; emails?: string[] };
}

export interface AgentResult {
  intent: string; agent: string; status: "done" | "needs_input" | string; message: string;
  data: Record<string, unknown> | null; proposals: unknown[];
}
export interface Approval {
  id: number; run_id: string | null; target_type: "application" | "document" | string; target_id: number;
  action: string; summary: string; requested_by: string; decision: string; comment: string;
  created_at: string; decided_at: string | null;
}
export interface Execution {
  approval_id: number; decision: string; status: string; reason?: string; sent?: boolean;
  manual_apply_url?: string | null; outbox_file?: string | null;
}
export interface Run {
  id: string; command: string; status: "completed" | "awaiting_approval" | "failed" | "running";
  plan: { steps?: { intent: string }[]; planner?: string }; results: AgentResult[]; execution: Execution[];
  summary: string; error: string | null; created_at: string; pending_approvals: Approval[];
}

export interface Doc {
  id: number; job_id: number | null; kind: string; status: "draft" | "approved" | "rejected";
  version: number; parent_id: number | null; content: string; created_by: string; created_at: string;
}

export interface Application {
  id: number; job_id: number; status: string; recipient_email: string | null; notes: string;
  email_document_id: number | null; resume_document_id: number | null; submitted_at: string | null;
  deliveries: { kind?: string; mode?: string; error?: string; at?: string }[]; updated_at: string;
  title: string; company: string; apply_url: string | null; email_draft: string | null; resume_draft: string | null;
}

export interface Job {
  id: number; source: string; title: string; company: string; location: string | null; url: string | null;
  employment_type: string | null; description: string; discovered_at: string;
}
export interface Analysis {
  id: number; job_id: number; fit_score: number; required_skills: string[]; matched_skills: string[];
  missing_skills: string[]; summary: string; created_at: string; job_title: string; company: string;
}

export interface Company {
  key: string; name: string; platform: string; careers_url: string; open_roles: number; india_roles: number;
  tech_roles: number; roles_for_you: number; apply_by_email: string[]; last_fetched: string | null; status: string;
  top_roles_for_you: { job_id: number; title: string; location: string | null; url: string | null }[];
}

export interface Stats {
  applications: Record<string, number>; applications_total: number; pending_approvals: number;
  drafts_to_review: number; runs: number; jobs_analysed: number; average_fit: number | null; best_fit: number | null;
  fit_distribution: { range: string; jobs: number }[]; top_gaps: { skill: string; jobs: number }[];
  recent_activity: { at: string | null; actor: string; action: string }[];
}

export interface EmailSettings { mode: "dry_run" | "redirect" | "live"; redirect_to: string | null; smtp_configured: boolean }
export interface Evaluation { score: number; strengths: string[]; weak_areas: string[]; tips: string[]; evaluator: string }
