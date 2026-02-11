/**
 * Typed fetch wrapper for the backend REST API.
 */

import type { DaemonStatus, RepoEventItem, WatchConfig } from "./types";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

async function apiFetch<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...options.headers,
    },
    ...options,
  });

  if (!res.ok) {
    const text = await res.text().catch(() => "Unknown error");
    throw new Error(`API ${res.status}: ${text}`);
  }

  if (res.status === 204) return undefined as T;
  return res.json();
}

// ── Repository types ──────────────────────────────────────────────────────────

export interface Repository {
  id: string;
  owner: string;
  name: string;
  full_name: string;
  default_branch: string;
  is_private: boolean;
  description: string | null;
  language: string | null;
  watch_ci: boolean;
  watch_issues: boolean;
  watch_prs: boolean;
  trigger_labels: string[] | null;
  auto_approve: boolean;
  max_fixes_per_day: number;
  polling_interval_seconds: number;
  last_polled_at: string | null;
  created_at: string;
}

export interface CreateRepoPayload {
  owner: string;
  name: string;
  full_name: string;
  default_branch?: string;
  is_private?: boolean;
  description?: string | null;
  language?: string | null;
}

// ── Task types ────────────────────────────────────────────────────────────────

export interface AgentTaskSummary {
  id: string;
  feature_request: string;
  status: string;
  mode: string;
  branch_name: string | null;
  pr_url: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}

// ── API functions ─────────────────────────────────────────────────────────────

export const api = {
  repos: {
    list: () => apiFetch<Repository[]>("/api/repos"),
    get: (id: string) => apiFetch<Repository>(`/api/repos/${id}`),
    create: (data: CreateRepoPayload) =>
      apiFetch<Repository>("/api/repos", {
        method: "POST",
        body: JSON.stringify(data),
      }),
    delete: (id: string) =>
      apiFetch<void>(`/api/repos/${id}`, { method: "DELETE" }),
    updateConfig: (id: string, config: Partial<WatchConfig>) =>
      apiFetch<Repository>(`/api/repos/${id}/config`, {
        method: "PUT",
        body: JSON.stringify(config),
      }),
  },
  tasks: {
    list: (repoId?: string) =>
      apiFetch<AgentTaskSummary[]>(
        `/api/tasks${repoId ? `?repository_id=${repoId}` : ""}`
      ),
    get: (id: string) => apiFetch<AgentTaskSummary>(`/api/tasks/${id}`),
    create: (data: { feature_request: string; mode?: string; repository_id?: string }) =>
      apiFetch<AgentTaskSummary>("/api/tasks", {
        method: "POST",
        body: JSON.stringify(data),
      }),
  },
  daemon: {
    status: () => apiFetch<DaemonStatus>("/api/daemon"),
    start: () =>
      apiFetch<{ started: boolean; message: string }>("/api/daemon/start", {
        method: "POST",
      }),
    stop: () =>
      apiFetch<{ stopped: boolean; message: string }>("/api/daemon/stop", {
        method: "POST",
      }),
  },
  events: {
    list: (opts?: { repository_id?: string; status?: string; limit?: number }) => {
      const params = new URLSearchParams();
      if (opts?.repository_id) params.set("repository_id", opts.repository_id);
      if (opts?.status) params.set("status", opts.status);
      if (opts?.limit) params.set("limit", String(opts.limit));
      const qs = params.toString();
      return apiFetch<RepoEventItem[]>(`/api/events${qs ? `?${qs}` : ""}`);
    },
    pending: () => apiFetch<RepoEventItem[]>("/api/events/pending"),
    approve: (eventId: string) =>
      apiFetch<{ status: string; event_id: string }>(`/api/events/${eventId}/approve`, {
        method: "POST",
      }),
    reject: (eventId: string) =>
      apiFetch<{ status: string; event_id: string }>(`/api/events/${eventId}/reject`, {
        method: "POST",
      }),
  },
};
