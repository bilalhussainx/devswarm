"use client";

import { useEffect, useRef } from "react";
import { cn } from "@/lib/utils";
import { useSwarmStore } from "@/stores/swarmStore";
import type { AgentEvent, ToolCallEvent } from "@/lib/types";

// ── Agent colors ─────────────────────────────────────────────────────────

const AGENT_COLORS: Record<string, string> = {
  coder: "text-indigo-400",
  tester: "text-emerald-400",
  reviewer: "text-amber-400",
  planner: "text-purple-400",
  integrator: "text-cyan-400",
  orchestrator: "text-zinc-400",
};

const AGENT_DOT_COLORS: Record<string, string> = {
  coder: "bg-indigo-500",
  tester: "bg-emerald-500",
  reviewer: "bg-amber-500",
  planner: "bg-purple-500",
  integrator: "bg-cyan-500",
  orchestrator: "bg-zinc-500",
};

const EVENT_ICONS: Record<string, string> = {
  swarm_started: "\uD83D\uDE80",
  planning_started: "\uD83E\uDDE0",
  planning_completed: "\u2705",
  task_started: "\u25B6\uFE0F",
  task_completed: "\u2714\uFE0F",
  task_failed: "\u274C",
  agent_thinking: "\uD83D\uDCAD",
  agent_tool_call: "\uD83D\uDD27",
  agent_tool_result: "\uD83D\uDCE5",
  review_requested: "\uD83D\uDD0D",
  code_diff_generated: "\uD83D\uDCDD",
  integration_started: "\uD83D\uDD17",
  integration_completed: "\uD83C\uDF89",
  swarm_completed: "\uD83C\uDF1F",
  swarm_failed: "\uD83D\uDCA5",
  replan_triggered: "\uD83D\uDD04",
};

// ── Helpers ──────────────────────────────────────────────────────────────

function formatTimestamp(ts: string): string {
  try {
    const d = new Date(ts);
    return d.toLocaleTimeString("en-US", {
      hour12: false,
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
  } catch {
    return "--:--:--";
  }
}

function truncate(str: string, max: number): string {
  return str.length > max ? str.slice(0, max) + "\u2026" : str;
}

function getEventLabel(eventType: string): string {
  return eventType
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

function formatArgs(input: Record<string, unknown>): string {
  const entries = Object.entries(input);
  if (entries.length === 0) return "";
  const [, val] = entries[0];
  if (typeof val === "string") return `"${truncate(val, 30)}"`;
  return truncate(JSON.stringify(val), 30);
}

function formatResult(tc: ToolCallEvent): string {
  if (tc.status === "pending") return "\u2026";
  if (!tc.tool_output) return "done";
  const result = tc.tool_output.result;
  if (typeof result === "string") return truncate(result, 40);
  return "done";
}

// ── Tool Call Row ────────────────────────────────────────────────────────

function ToolCallRow({ tc }: { tc: ToolCallEvent }) {
  const agentType = tc.agent_id.replace(/_\d+$/, "");
  const color = AGENT_COLORS[agentType] || "text-zinc-400";

  return (
    <div className="flex items-start gap-2 py-1.5 px-3 hover:bg-zinc-800/30 transition-colors">
      <span className="text-zinc-600 shrink-0 text-[10px] font-mono pt-0.5">
        {formatTimestamp(tc.timestamp)}
      </span>
      <span className={cn("shrink-0 font-semibold text-xs", color)}>
        {truncate(tc.agent_id, 12)}
      </span>
      <div className="flex-1 min-w-0">
        <span className="text-xs text-zinc-300">
          {tc.tool_name}
          <span className="text-zinc-600">({formatArgs(tc.tool_input)})</span>
        </span>
        <div className="flex items-center gap-1 mt-0.5">
          <span className="text-zinc-700 text-[10px]">{"\u2192"}</span>
          <span
            className={cn(
              "text-[10px] truncate",
              tc.status === "pending"
                ? "text-amber-400"
                : tc.status === "error"
                ? "text-red-400"
                : "text-emerald-400/70"
            )}
          >
            {tc.status === "pending" && (
              <span className="inline-block w-2.5 h-2.5 border border-amber-400 border-t-transparent rounded-full animate-spin mr-1 align-text-bottom" />
            )}
            {formatResult(tc)}
          </span>
        </div>
      </div>
    </div>
  );
}

// ── Activity Event Row ───────────────────────────────────────────────────

function ActivityRow({ event }: { event: AgentEvent }) {
  const agentType = event.agent_type || event.agent_id.replace(/_\d+$/, "");
  const dotColor = AGENT_DOT_COLORS[agentType] || "bg-zinc-500";
  const icon = EVENT_ICONS[event.event_type] || "\u2022";
  const label = getEventLabel(event.event_type);

  // Skip noisy thinking events in the activity feed
  if (event.event_type === "agent_thinking") return null;

  return (
    <div className="flex items-start gap-2 py-1.5 px-3 hover:bg-zinc-800/30 transition-colors group">
      <span className="text-zinc-600 shrink-0 text-[10px] font-mono pt-0.5">
        {formatTimestamp(event.timestamp)}
      </span>
      <span className={cn("shrink-0 h-1.5 w-1.5 rounded-full mt-1.5", dotColor)} />
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-1.5">
          <span className="text-xs">{icon}</span>
          <span className="text-xs font-medium text-zinc-200">{label}</span>
          {event.task_id && (
            <span className="text-[10px] text-zinc-600 font-mono">
              {event.task_id}
            </span>
          )}
        </div>
        {event.message && event.message !== label && (
          <p className="text-[10px] text-zinc-500 truncate mt-0.5 pl-5">
            {truncate(event.message, 80)}
          </p>
        )}
      </div>
    </div>
  );
}

// ── Main Component ───────────────────────────────────────────────────────

export default function ToolCallLog() {
  const toolCalls = useSwarmStore((s) => s.toolCalls);
  const events = useSwarmStore((s) => s.events);
  const scrollRef = useRef<HTMLDivElement>(null);

  const hasToolCalls = toolCalls.length > 0;

  // Filter events for activity feed (exclude thinking - too noisy)
  const activityEvents = events.filter(
    (e) => e.event_type !== "agent_thinking"
  );

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [toolCalls.length, activityEvents.length]);

  // Empty state
  if (!hasToolCalls && activityEvents.length === 0) {
    return (
      <div className="flex h-full items-center justify-center text-muted-foreground p-4">
        <div className="text-center space-y-2">
          <div className="text-3xl opacity-20">{"\uD83D\uDD27"}</div>
          <p className="text-sm">Activity and tool calls will appear here</p>
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col h-full">
      {/* Header with counts */}
      <div className="flex items-center gap-3 px-3 py-2 border-b border-border bg-card/50 shrink-0">
        <span className="text-xs font-medium text-foreground">Activity Feed</span>
        <div className="ml-auto flex items-center gap-2">
          {hasToolCalls && (
            <span className="text-[10px] bg-amber-500/20 text-amber-300 px-1.5 py-0.5 rounded-full font-medium">
              {toolCalls.length} tool calls
            </span>
          )}
          <span className="text-[10px] bg-zinc-700/50 text-zinc-400 px-1.5 py-0.5 rounded-full">
            {activityEvents.length} events
          </span>
        </div>
      </div>

      {/* Event list */}
      <div
        ref={scrollRef}
        className="flex-1 overflow-y-auto divide-y divide-zinc-800/50"
      >
        {/* Show tool calls first if any exist */}
        {hasToolCalls && (
          <div>
            <div className="px-3 py-1.5 bg-zinc-800/20 sticky top-0 z-10">
              <span className="text-[10px] text-zinc-500 font-semibold uppercase tracking-wider">
                Tool Calls
              </span>
            </div>
            {toolCalls.map((tc) => (
              <ToolCallRow key={tc.id} tc={tc} />
            ))}
          </div>
        )}

        {/* Always show activity feed */}
        <div>
          {hasToolCalls && (
            <div className="px-3 py-1.5 bg-zinc-800/20 sticky top-0 z-10">
              <span className="text-[10px] text-zinc-500 font-semibold uppercase tracking-wider">
                Events
              </span>
            </div>
          )}
          {activityEvents.map((event, i) => (
            <ActivityRow key={`${event.event_type}-${i}`} event={event} />
          ))}
        </div>
      </div>
    </div>
  );
}
