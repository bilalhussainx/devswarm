"use client";

import { useEffect, useRef, useState, useMemo } from "react";
import { cn } from "@/lib/utils";
import { useSwarmStore } from "@/stores/swarmStore";

const AGENT_ICONS: Record<string, string> = {
  planner: "\uD83E\uDDE0",
  coder: "\u26A1",
  reviewer: "\uD83D\uDD0D",
  tester: "\uD83E\uDDEA",
  integrator: "\uD83D\uDD27",
};

const AGENT_COLORS: Record<string, string> = {
  planner: "text-purple-400",
  coder: "text-indigo-400",
  reviewer: "text-amber-400",
  tester: "text-emerald-400",
  integrator: "text-cyan-400",
};

const AGENT_BG: Record<string, string> = {
  planner: "bg-purple-500/10 border-purple-500/20",
  coder: "bg-indigo-500/10 border-indigo-500/20",
  reviewer: "bg-amber-500/10 border-amber-500/20",
  tester: "bg-emerald-500/10 border-emerald-500/20",
  integrator: "bg-cyan-500/10 border-cyan-500/20",
};

// ── Parse thinking stream into structured blocks ──────────────────────────

interface TextBlock {
  type: "text";
  content: string;
}

interface JsonBlock {
  type: "json";
  raw: string;
  parsed: Record<string, unknown> | null;
  label: string; // e.g. "Execution Plan", "Result"
}

interface ToolBlock {
  type: "tool";
  name: string;
  args: string;
  result?: string;
}

type StreamBlock = TextBlock | JsonBlock | ToolBlock;

function parseThinkingStream(stream: string): StreamBlock[] {
  if (!stream) return [];

  const blocks: StreamBlock[] = [];
  const lines = stream.split("\n");
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];

    // Detect fenced code blocks (```json ... ```)
    if (line.trim().startsWith("```")) {
      const lang = line.trim().replace("```", "").trim();
      const codeLines: string[] = [];
      i++;
      while (i < lines.length && !lines[i].trim().startsWith("```")) {
        codeLines.push(lines[i]);
        i++;
      }
      i++; // skip closing ```

      const raw = codeLines.join("\n");
      if (lang === "json" || raw.trim().startsWith("{")) {
        let parsed: Record<string, unknown> | null = null;
        try {
          parsed = JSON.parse(raw);
        } catch {
          /* not valid json */
        }
        const label = parsed?.["parallel_groups"]
          ? "Execution Plan"
          : parsed?.["success"] !== undefined
          ? "Result"
          : parsed?.["branch_name"]
          ? "Integration Result"
          : "JSON Output";
        blocks.push({ type: "json", raw, parsed, label });
      } else {
        blocks.push({ type: "text", content: raw });
      }
      continue;
    }

    // Detect inline JSON objects on a single line
    if (line.trim().startsWith("{") && line.trim().endsWith("}")) {
      try {
        const parsed = JSON.parse(line.trim());
        const label = parsed?.["success"] !== undefined ? "Result" : "Data";
        blocks.push({ type: "json", raw: line.trim(), parsed, label });
        i++;
        continue;
      } catch {
        // Not valid JSON, fall through
      }
    }

    // Regular text line
    if (line.trim()) {
      // Accumulate consecutive text lines
      const textLines: string[] = [line];
      i++;
      while (
        i < lines.length &&
        !lines[i].trim().startsWith("```") &&
        !(lines[i].trim().startsWith("{") && lines[i].trim().endsWith("}"))
      ) {
        textLines.push(lines[i]);
        i++;
      }
      blocks.push({ type: "text", content: textLines.join("\n") });
    } else {
      i++;
    }
  }

  return blocks;
}

// ── Collapsible JSON viewer ──────────────────────────────────────────────

function JsonViewer({ block }: { block: JsonBlock }) {
  const [expanded, setExpanded] = useState(false);

  // If it's an execution plan, render it nicely
  if (block.parsed?.["subtasks"] && Array.isArray(block.parsed["subtasks"])) {
    const subtasks = block.parsed["subtasks"] as Array<Record<string, unknown>>;
    return (
      <div className="my-2 rounded-lg border border-purple-500/20 bg-purple-500/5 overflow-hidden">
        <button
          onClick={() => setExpanded(!expanded)}
          className="w-full flex items-center gap-2 px-3 py-2 text-xs text-purple-300 hover:bg-purple-500/10 transition-colors"
        >
          <span className={cn("transition-transform", expanded && "rotate-90")}>
            {"\u25B6"}
          </span>
          <span className="font-semibold">{block.label}</span>
          <span className="text-purple-400/60 ml-auto">
            {subtasks.length} tasks
          </span>
        </button>
        {expanded && (
          <div className="px-3 pb-3 space-y-1.5">
            {subtasks.map((st, idx) => (
              <div
                key={idx}
                className="flex items-start gap-2 py-1.5 px-2 rounded bg-zinc-800/50"
              >
                <span className="text-xs text-zinc-500 font-mono shrink-0 w-16">
                  {(st.id as string) || `task_${idx + 1}`}
                </span>
                <span className="text-xs font-medium text-zinc-200">
                  {st.title as string}
                </span>
                <span
                  className={cn(
                    "ml-auto text-[10px] px-1.5 py-0.5 rounded-full font-medium shrink-0",
                    st.agent_type === "coder" && "bg-indigo-500/20 text-indigo-300",
                    st.agent_type === "tester" && "bg-emerald-500/20 text-emerald-300",
                    st.agent_type === "reviewer" && "bg-amber-500/20 text-amber-300"
                  )}
                >
                  {st.agent_type as string}
                </span>
              </div>
            ))}
          </div>
        )}
      </div>
    );
  }

  // Generic JSON block
  return (
    <div className="my-2 rounded-lg border border-zinc-700/50 bg-zinc-800/30 overflow-hidden">
      <button
        onClick={() => setExpanded(!expanded)}
        className="w-full flex items-center gap-2 px-3 py-2 text-xs text-zinc-300 hover:bg-zinc-700/30 transition-colors"
      >
        <span className={cn("transition-transform", expanded && "rotate-90")}>
          {"\u25B6"}
        </span>
        <span className="font-semibold">{block.label}</span>
        {block.parsed?.["success"] !== undefined && (
          <span
            className={cn(
              "ml-2 text-[10px] px-1.5 py-0.5 rounded-full font-bold",
              block.parsed["success"]
                ? "bg-emerald-500/20 text-emerald-300"
                : "bg-red-500/20 text-red-300"
            )}
          >
            {block.parsed["success"] ? "SUCCESS" : "FAILED"}
          </span>
        )}
      </button>
      {expanded && (
        <pre className="px-3 pb-3 text-[11px] text-zinc-400 overflow-x-auto">
          {JSON.stringify(block.parsed ?? block.raw, null, 2)}
        </pre>
      )}
    </div>
  );
}

// ── Text block renderer ──────────────────────────────────────────────────

function TextBlockRenderer({ content }: { content: string }) {
  // Clean up common LLM noise
  const cleaned = content
    .replace(/^(Here is|I will|Let me|Now I|Based on).*?:\s*/gm, "")
    .trim();

  if (!cleaned) return null;

  return (
    <div className="text-zinc-300 text-xs leading-relaxed whitespace-pre-wrap">
      {cleaned}
    </div>
  );
}

// ── Single agent view ────────────────────────────────────────────────────

function AgentStreamView({
  agentId,
  type,
  status,
  stream,
  compact,
}: {
  agentId: string;
  type: string;
  status: string;
  stream: string;
  compact?: boolean;
}) {
  const blocks = useMemo(() => parseThinkingStream(stream), [stream]);
  const icon = AGENT_ICONS[type] || "\u2699";
  const color = AGENT_COLORS[type] || "text-zinc-400";
  const bg = AGENT_BG[type] || "bg-zinc-500/10 border-zinc-500/20";

  return (
    <div className={compact ? "" : "space-y-1"}>
      {compact && (
        <div className="flex items-center gap-2 mb-2">
          <span className="text-base">{icon}</span>
          <span className={cn("text-xs font-bold uppercase tracking-wider", color)}>
            {type}
          </span>
          <span className="text-[10px] text-zinc-600 font-mono">{agentId}</span>
          <span
            className={cn(
              "ml-auto h-2 w-2 rounded-full",
              status === "thinking" && "bg-indigo-500 animate-pulse",
              status === "tool_calling" && "bg-amber-500 animate-pulse",
              status === "done" && "bg-emerald-500",
              status === "error" && "bg-red-500",
              status === "idle" && "bg-zinc-600"
            )}
          />
        </div>
      )}
      <div className={cn(compact && "pl-6 border-l-2 border-zinc-800")}>
        {blocks.length === 0 ? (
          <div className="text-zinc-600 text-xs italic">Waiting for output...</div>
        ) : (
          blocks.map((block, i) => {
            if (block.type === "json") {
              return <JsonViewer key={i} block={block} />;
            }
            return <TextBlockRenderer key={i} content={block.content} />;
          })
        )}
        {(status === "thinking" || status === "tool_calling") && (
          <span className="inline-block w-1.5 h-3.5 bg-indigo-500 animate-pulse ml-0.5 align-text-bottom rounded-sm" />
        )}
      </div>
    </div>
  );
}

// ── Main Component ───────────────────────────────────────────────────────

export default function AgentReasoningStream() {
  const selectedAgentId = useSwarmStore((s) => s.selectedAgentId);
  const agents = useSwarmStore((s) => s.agents);
  const swarmStatus = useSwarmStore((s) => s.swarmStatus);
  const scrollRef = useRef<HTMLDivElement>(null);

  const agent = selectedAgentId ? agents.get(selectedAgentId) : null;
  const allAgents = Array.from(agents.values());
  const hasAnyThinking = allAgents.some((a) => a.thinkingStream.length > 0);

  // Auto-scroll
  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [agent?.thinkingStream, hasAnyThinking, allAgents.length]);

  // Empty state
  if (!agent && !hasAnyThinking) {
    return (
      <div className="flex h-full items-center justify-center text-muted-foreground p-4">
        <div className="text-center space-y-2">
          <div className="text-3xl opacity-20">{"\uD83E\uDDE0"}</div>
          <p className="text-sm">
            {swarmStatus === "idle"
              ? "Start a swarm to see agent reasoning"
              : swarmStatus === "planning"
              ? "Waiting for planning agent..."
              : "Waiting for agent output..."}
          </p>
        </div>
      </div>
    );
  }

  // All agents combined view (no selection)
  if (!agent) {
    return (
      <div className="flex flex-col h-full">
        <div className="flex items-center gap-2 px-4 py-2 border-b border-border bg-card/50">
          <span className="text-sm font-medium text-foreground">All Agents</span>
          <span className="text-[10px] text-muted-foreground bg-zinc-800 px-2 py-0.5 rounded-full">
            click a DAG node to focus
          </span>
        </div>
        <div
          ref={scrollRef}
          className="flex-1 overflow-y-auto p-4 bg-zinc-900/50 space-y-4"
        >
          {allAgents
            .filter((a) => a.thinkingStream.length > 0)
            .map((a) => (
              <AgentStreamView
                key={a.id}
                agentId={a.id}
                type={a.type}
                status={a.status}
                stream={a.thinkingStream}
                compact
              />
            ))}
        </div>
      </div>
    );
  }

  // Single agent focused view
  const icon = AGENT_ICONS[agent.type] || "\u2699";
  const color = AGENT_COLORS[agent.type] || "text-zinc-400";

  return (
    <div className="flex flex-col h-full">
      <div className="flex items-center gap-2 px-4 py-2 border-b border-border bg-card/50">
        <span className="text-lg">{icon}</span>
        <span className={cn("text-sm font-bold", color)}>
          {agent.type.charAt(0).toUpperCase() + agent.type.slice(1)}
        </span>
        <span className="text-[10px] font-mono text-muted-foreground">
          {agent.id}
        </span>
        <div className="ml-auto flex items-center gap-1.5">
          <span
            className={cn(
              "h-2 w-2 rounded-full",
              agent.status === "thinking" && "bg-indigo-500 animate-pulse",
              agent.status === "tool_calling" && "bg-amber-500 animate-pulse",
              agent.status === "done" && "bg-emerald-500",
              agent.status === "error" && "bg-red-500",
              agent.status === "idle" && "bg-zinc-600"
            )}
          />
          <span className="text-[10px] text-muted-foreground capitalize font-medium">
            {agent.status}
          </span>
        </div>
      </div>

      <div
        ref={scrollRef}
        className="flex-1 overflow-y-auto p-4 bg-zinc-900/50"
      >
        <AgentStreamView
          agentId={agent.id}
          type={agent.type}
          status={agent.status}
          stream={agent.thinkingStream}
        />
      </div>
    </div>
  );
}
