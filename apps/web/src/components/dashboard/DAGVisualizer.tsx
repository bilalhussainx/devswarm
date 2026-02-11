"use client";

import { useCallback, useEffect, useMemo } from "react";
import ReactFlow, {
  Background,
  Controls,
  Edge,
  MarkerType,
  Node,
  Position,
  useEdgesState,
  useNodesState,
} from "reactflow";
import "reactflow/dist/style.css";
import { cn } from "@/lib/utils";
import { useSwarmStore } from "@/stores/swarmStore";
import type { SubTask, SubTaskStatus } from "@/lib/types";

// ── Status visual config ─────────────────────────────────────────────────

const STATUS_CONFIG: Record<
  SubTaskStatus,
  {
    gradient: string;
    border: string;
    text: string;
    glow: string;
    iconBg: string;
    ring?: string;
  }
> = {
  pending: {
    gradient: "from-zinc-800/80 to-zinc-900/80",
    border: "border-zinc-700/60",
    text: "text-zinc-400",
    glow: "",
    iconBg: "bg-zinc-700/50",
  },
  blocked: {
    gradient: "from-zinc-800/60 to-zinc-900/60",
    border: "border-zinc-700/40",
    text: "text-zinc-500",
    glow: "",
    iconBg: "bg-zinc-700/30",
  },
  running: {
    gradient: "from-indigo-950/80 to-violet-950/80",
    border: "border-indigo-500/60",
    text: "text-indigo-200",
    glow: "shadow-[0_0_25px_rgba(99,102,241,0.25),0_0_50px_rgba(99,102,241,0.10)]",
    iconBg: "bg-indigo-500/20",
    ring: "ring-2 ring-indigo-500/40 ring-offset-1 ring-offset-transparent",
  },
  completed: {
    gradient: "from-emerald-950/80 to-green-950/80",
    border: "border-emerald-500/50",
    text: "text-emerald-200",
    glow: "shadow-[0_0_20px_rgba(16,185,129,0.15)]",
    iconBg: "bg-emerald-500/20",
  },
  failed: {
    gradient: "from-red-950/80 to-rose-950/80",
    border: "border-red-500/50",
    text: "text-red-200",
    glow: "shadow-[0_0_20px_rgba(239,68,68,0.2)]",
    iconBg: "bg-red-500/20",
  },
  needs_review: {
    gradient: "from-amber-950/80 to-orange-950/80",
    border: "border-amber-500/50",
    text: "text-amber-200",
    glow: "shadow-[0_0_20px_rgba(245,158,11,0.15)]",
    iconBg: "bg-amber-500/20",
  },
};

const AGENT_TYPE_CONFIG: Record<
  string,
  { icon: string; label: string; accent: string }
> = {
  coder: { icon: "\u26A1", label: "Coder", accent: "text-indigo-400" },
  tester: { icon: "\uD83E\uDDEA", label: "Tester", accent: "text-emerald-400" },
  reviewer: { icon: "\uD83D\uDD0D", label: "Reviewer", accent: "text-amber-400" },
  planner: { icon: "\uD83E\uDDE0", label: "Planner", accent: "text-purple-400" },
  integrator: { icon: "\uD83D\uDD27", label: "Integrator", accent: "text-cyan-400" },
};

const STATUS_ICONS: Record<SubTaskStatus, string> = {
  pending: "\u25CB",
  blocked: "\u25CB",
  running: "\u25CF",
  completed: "\u2713",
  failed: "\u2717",
  needs_review: "\u25C6",
};

// ── Custom Task Node ─────────────────────────────────────────────────────

function TaskNode({ data }: { data: SubTask & { selected: boolean } }) {
  const config = STATUS_CONFIG[data.status] || STATUS_CONFIG.pending;
  const agentConfig = AGENT_TYPE_CONFIG[data.agent_type] || {
    icon: "\u2699",
    label: data.agent_type,
    accent: "text-zinc-400",
  };
  const statusIcon = STATUS_ICONS[data.status] || "\u25CB";
  const isActive = data.status === "running";

  return (
    <div
      className={cn(
        "relative rounded-xl border px-4 py-3 min-w-[220px] max-w-[280px]",
        "bg-gradient-to-br backdrop-blur-sm",
        "cursor-pointer transition-all duration-300",
        config.gradient,
        config.border,
        config.glow,
        config.ring,
        data.selected && "ring-2 ring-indigo-400 ring-offset-2 ring-offset-zinc-900",
        isActive && "dag-node-pulse"
      )}
    >
      {/* Animated border for running nodes */}
      {isActive && (
        <div className="absolute inset-0 rounded-xl overflow-hidden pointer-events-none">
          <div className="absolute inset-[-2px] rounded-xl dag-border-spin" />
        </div>
      )}

      {/* Top row: agent type + status */}
      <div className="flex items-center justify-between mb-2 relative">
        <div className="flex items-center gap-1.5">
          <span
            className={cn(
              "inline-flex items-center justify-center w-6 h-6 rounded-lg text-sm",
              config.iconBg
            )}
          >
            {agentConfig.icon}
          </span>
          <span className={cn("text-[10px] font-bold uppercase tracking-wider", agentConfig.accent)}>
            {agentConfig.label}
          </span>
        </div>

        <span
          className={cn(
            "flex items-center justify-center w-6 h-6 rounded-full text-xs font-bold",
            data.status === "completed" && "bg-emerald-500/20 text-emerald-300",
            data.status === "failed" && "bg-red-500/20 text-red-300",
            data.status === "running" && "bg-indigo-500/20 text-indigo-300",
            data.status === "needs_review" && "bg-amber-500/20 text-amber-300",
            (data.status === "pending" || data.status === "blocked") &&
              "bg-zinc-700/30 text-zinc-500"
          )}
        >
          {statusIcon}
        </span>
      </div>

      {/* Task title */}
      <p className={cn("text-xs font-medium leading-snug mb-1.5", config.text)}>
        {data.title}
      </p>

      {/* Bottom row: agent ID + progress */}
      <div className="flex items-center gap-2">
        {data.assigned_agent_id && (
          <span className="text-[10px] text-zinc-500 font-mono truncate">
            {data.assigned_agent_id}
          </span>
        )}

        {/* Status label */}
        <span
          className={cn(
            "ml-auto text-[9px] px-1.5 py-0.5 rounded-full font-semibold uppercase tracking-wider",
            data.status === "completed" && "bg-emerald-500/10 text-emerald-400/80",
            data.status === "failed" && "bg-red-500/10 text-red-400/80",
            data.status === "running" && "bg-indigo-500/10 text-indigo-400/80",
            data.status === "needs_review" && "bg-amber-500/10 text-amber-400/80",
            data.status === "pending" && "bg-zinc-700/20 text-zinc-500",
            data.status === "blocked" && "bg-zinc-700/10 text-zinc-600"
          )}
        >
          {data.status === "needs_review" ? "review" : data.status}
        </span>
      </div>

      {/* Progress bar for running nodes */}
      {isActive && (
        <div className="mt-2 h-0.5 rounded-full bg-zinc-700/50 overflow-hidden">
          <div className="h-full bg-gradient-to-r from-indigo-500 to-violet-500 rounded-full dag-progress-bar" />
        </div>
      )}
    </div>
  );
}

const nodeTypes = { taskNode: TaskNode };

// ── Layout ───────────────────────────────────────────────────────────────

function layoutNodes(
  subtasks: SubTask[],
  edges: [string, string][]
): { nodes: Node[]; edges: Edge[] } {
  const depthMap = new Map<string, number>();
  const idSet = new Set(subtasks.map((s) => s.id));

  function getDepth(id: string, visited: Set<string>): number {
    if (depthMap.has(id)) return depthMap.get(id)!;
    if (visited.has(id)) return 0;
    visited.add(id);

    const task = subtasks.find((t) => t.id === id);
    if (!task || task.dependencies.length === 0) {
      depthMap.set(id, 0);
      return 0;
    }

    let maxParent = 0;
    for (const dep of task.dependencies) {
      if (idSet.has(dep)) {
        maxParent = Math.max(maxParent, getDepth(dep, visited) + 1);
      }
    }
    depthMap.set(id, maxParent);
    return maxParent;
  }

  for (const st of subtasks) {
    getDepth(st.id, new Set());
  }

  const layers = new Map<number, SubTask[]>();
  for (const st of subtasks) {
    const depth = depthMap.get(st.id) ?? 0;
    if (!layers.has(depth)) layers.set(depth, []);
    layers.get(depth)!.push(st);
  }

  const NODE_W = 280;
  const NODE_H = 110;
  const GAP_X = 50;
  const GAP_Y = 70;

  const rfNodes: Node[] = [];
  const sortedLayers = [...layers.entries()].sort((a, b) => a[0] - b[0]);

  for (const [layerIdx, tasks] of sortedLayers) {
    const totalWidth = tasks.length * NODE_W + (tasks.length - 1) * GAP_X;
    const startX = -totalWidth / 2;

    tasks.forEach((task, i) => {
      rfNodes.push({
        id: task.id,
        type: "taskNode",
        position: {
          x: startX + i * (NODE_W + GAP_X),
          y: layerIdx * (NODE_H + GAP_Y),
        },
        data: { ...task, selected: false },
        sourcePosition: Position.Bottom,
        targetPosition: Position.Top,
      });
    });
  }

  const rfEdges: Edge[] = edges.map(([from, to]) => {
    const fromTask = subtasks.find((s) => s.id === from);
    const toTask = subtasks.find((s) => s.id === to);
    const isActive =
      fromTask?.status === "completed" && toTask?.status === "running";
    const isCompleted =
      fromTask?.status === "completed" && toTask?.status === "completed";
    const isFailed =
      toTask?.status === "failed";

    return {
      id: `e-${from}-${to}`,
      source: from,
      target: to,
      markerEnd: {
        type: MarkerType.ArrowClosed,
        width: 14,
        height: 14,
        color: isCompleted
          ? "#10b981"
          : isActive
          ? "#818cf8"
          : isFailed
          ? "#ef4444"
          : "#3f3f46",
      },
      style: {
        stroke: isCompleted
          ? "#10b981"
          : isActive
          ? "#818cf8"
          : isFailed
          ? "#ef4444"
          : "#3f3f46",
        strokeWidth: isActive ? 2.5 : isCompleted ? 2 : 1.5,
        strokeDasharray: isCompleted || isActive ? undefined : "6 4",
      },
      animated: isActive,
    };
  });

  return { nodes: rfNodes, edges: rfEdges };
}

// ── Component ────────────────────────────────────────────────────────────

export default function DAGVisualizer() {
  const dag = useSwarmStore((s) => s.dag);
  const selectedTaskId = useSwarmStore((s) => s.selectedTaskId);
  const setSelectedTaskId = useSwarmStore((s) => s.setSelectedTaskId);

  const [nodes, setNodes, onNodesChange] = useNodesState([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState([]);

  useEffect(() => {
    if (!dag) {
      setNodes([]);
      setEdges([]);
      return;
    }

    const layout = layoutNodes(dag.subtasks, dag.edges);

    const nodesWithSelection = layout.nodes.map((n) => ({
      ...n,
      data: { ...n.data, selected: n.id === selectedTaskId },
    }));

    setNodes(nodesWithSelection);
    setEdges(layout.edges);
  }, [dag, selectedTaskId, setNodes, setEdges]);

  const onNodeClick = useCallback(
    (_: any, node: Node) => {
      setSelectedTaskId(node.id);
      const task = dag?.subtasks.find((s) => s.id === node.id);
      if (task?.assigned_agent_id) {
        useSwarmStore.getState().setSelectedAgentId(task.assigned_agent_id);
      }
    },
    [dag, setSelectedTaskId]
  );

  if (!dag) {
    return (
      <div className="flex h-full items-center justify-center text-muted-foreground">
        <div className="text-center space-y-3">
          <div className="relative inline-block">
            <div className="text-5xl opacity-10">{"\u2B21"}</div>
            <div className="absolute inset-0 text-5xl opacity-5 animate-ping">{"\u2B21"}</div>
          </div>
          <p className="text-sm text-zinc-500">DAG will appear after planning</p>
        </div>
      </div>
    );
  }

  // Calculate stats
  const total = dag.subtasks.length;
  const completed = dag.subtasks.filter((s) => s.status === "completed").length;
  const running = dag.subtasks.filter((s) => s.status === "running").length;
  const failed = dag.subtasks.filter((s) => s.status === "failed").length;

  return (
    <div className="h-full w-full relative">
      {/* Stats overlay */}
      <div className="absolute top-3 left-3 z-10 flex items-center gap-2">
        <div className="flex items-center gap-1.5 bg-zinc-900/80 backdrop-blur-sm border border-zinc-800 rounded-lg px-2.5 py-1.5 text-[10px]">
          <span className="text-zinc-400">{total} tasks</span>
          {completed > 0 && (
            <>
              <span className="text-zinc-700">|</span>
              <span className="text-emerald-400">{completed} done</span>
            </>
          )}
          {running > 0 && (
            <>
              <span className="text-zinc-700">|</span>
              <span className="text-indigo-400">{running} running</span>
            </>
          )}
          {failed > 0 && (
            <>
              <span className="text-zinc-700">|</span>
              <span className="text-red-400">{failed} failed</span>
            </>
          )}
        </div>
      </div>

      <ReactFlow
        nodes={nodes}
        edges={edges}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        onNodeClick={onNodeClick}
        nodeTypes={nodeTypes}
        fitView
        fitViewOptions={{ padding: 0.3 }}
        minZoom={0.3}
        maxZoom={1.5}
        proOptions={{ hideAttribution: true }}
        className="bg-transparent"
      >
        <Background color="#1a1a2e" gap={24} size={1} />
        <Controls
          className="!bg-zinc-900/80 !border-zinc-800 !shadow-xl !backdrop-blur-sm [&>button]:!bg-zinc-800 [&>button]:!border-zinc-700 [&>button:hover]:!bg-zinc-700 [&>button>svg]:!fill-zinc-300"
          showInteractive={false}
        />
      </ReactFlow>
    </div>
  );
}
