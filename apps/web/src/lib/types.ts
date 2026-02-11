// ── Repository & User ────────────────────────────────────────────────────────

export interface DevSwarmUser {
  id: string;
  name: string | null;
  email: string | null;
  image: string | null;
}

export interface WatchConfig {
  watch_ci: boolean;
  watch_issues: boolean;
  watch_prs: boolean;
  trigger_labels: string[] | null;
  auto_approve: boolean;
  max_fixes_per_day: number;
  polling_interval_seconds: number;
}

export interface DevSwarmRepository extends WatchConfig {
  id: string;
  owner: string;
  name: string;
  full_name: string;
  default_branch: string;
  is_private: boolean;
  description: string | null;
  language: string | null;
  last_polled_at: string | null;
  created_at: string;
}

// ── SubTask ──────────────────────────────────────────────────────────────────

export type AgentType = "coder" | "tester" | "reviewer";

export type SubTaskStatus =
  | "pending"
  | "running"
  | "completed"
  | "failed"
  | "blocked"
  | "needs_review";

export interface SubTask {
  id: string;
  title: string;
  description: string;
  agent_type: AgentType;
  dependencies: string[];
  status: SubTaskStatus;
  assigned_agent_id: string | null;
  result: Record<string, unknown> | null;
  error: string | null;
  files_to_modify: string[];
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
}

// ── TaskDAG ──────────────────────────────────────────────────────────────────

export type DAGStatus =
  | "planning"
  | "executing"
  | "reviewing"
  | "completed"
  | "failed";

export interface TaskDAG {
  id: string;
  feature_request: string;
  subtasks: SubTask[];
  edges: [string, string][];
  status: DAGStatus;
  created_at: string;
}

// ── ExecutionPlan ────────────────────────────────────────────────────────────

export interface ExecutionPlan {
  dag: TaskDAG;
  parallel_groups: string[][];
  estimated_duration_seconds: number;
}

// ── AgentEvent ───────────────────────────────────────────────────────────────

export type AgentEventType =
  | "swarm_started"
  | "planning_started"
  | "planning_completed"
  | "task_started"
  | "task_progress"
  | "task_completed"
  | "task_failed"
  | "agent_thinking"
  | "agent_tool_call"
  | "agent_tool_result"
  | "code_diff_generated"
  | "review_requested"
  | "human_approval_needed"
  | "human_approval_received"
  | "integration_started"
  | "integration_completed"
  | "swarm_completed"
  | "swarm_failed"
  | "replan_triggered"
  | "daemon_started"
  | "daemon_stopped"
  | "daemon_event"
  | "daemon_approval_needed";

export interface AgentEvent {
  event_type: AgentEventType;
  agent_id: string;
  agent_type: string;
  task_id: string | null;
  timestamp: string;
  data: Record<string, unknown>;
  message: string;
}

// ── Frontend-specific types ──────────────────────────────────────────────────

export type ConnectionStatus = "disconnected" | "connecting" | "connected";

export type SwarmStatus =
  | "idle"
  | "planning"
  | "executing"
  | "reviewing"
  | "completed"
  | "failed";

export type AgentStatusType = "idle" | "thinking" | "tool_calling" | "done" | "error";

export interface AgentState {
  id: string;
  type: string;
  status: AgentStatusType;
  currentTaskId: string | null;
  thinkingStream: string;
}

export interface ToolCallEvent {
  id: string;
  agent_id: string;
  tool_name: string;
  tool_input: Record<string, unknown>;
  tool_output: Record<string, unknown> | null;
  timestamp: string;
  status: "pending" | "completed" | "error";
}

export interface CodeDiff {
  task_id: string;
  file_path: string;
  old_content: string;
  new_content: string;
  diff: string;
  timestamp: string;
}

export interface ApprovalRequest {
  id: string;
  task_id: string;
  agent_id: string;
  message: string;
  details: Record<string, unknown>;
  timestamp: string;
}

// ── Daemon types ───────────────────────────────────────────────────────────

export interface DaemonStatus {
  is_running: boolean;
  started_at: string | null;
  last_poll_at: string | null;
  repos_watched: number;
  total_events_today: number;
  error_message: string | null;
}

export interface RepoEventItem {
  id: string;
  repository_id: string;
  source: "ci" | "issue" | "pr";
  event_type: string;
  title: string;
  external_url: string | null;
  status: string;
  triage_decision: string | null;
  triage_confidence: number | null;
  triage_reasoning: string | null;
  triage_category: string | null;
  triage_estimated_size: string | null;
  created_at: string;
}
