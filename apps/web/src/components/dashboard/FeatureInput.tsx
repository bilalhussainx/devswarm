"use client";

import { useState } from "react";
import { cn } from "@/lib/utils";
import { useSwarmStore } from "@/stores/swarmStore";

interface FeatureInputProps {
  onStartSwarm: (featureRequest: string) => void;
  onCancel: () => void;
}

const STATUS_BADGES: Record<string, { label: string; color: string }> = {
  idle: { label: "Ready", color: "text-zinc-400" },
  planning: { label: "Planning...", color: "text-purple-400" },
  executing: { label: "Executing", color: "text-indigo-400" },
  reviewing: { label: "Reviewing...", color: "text-amber-400" },
  completed: { label: "Complete", color: "text-emerald-400" },
  failed: { label: "Failed", color: "text-red-400" },
};

export default function FeatureInput({ onStartSwarm, onCancel }: FeatureInputProps) {
  const [input, setInput] = useState("");
  const swarmStatus = useSwarmStore((s) => s.swarmStatus);
  const dag = useSwarmStore((s) => s.dag);

  const isRunning = swarmStatus !== "idle" && swarmStatus !== "completed" && swarmStatus !== "failed";
  const badge = STATUS_BADGES[swarmStatus] || STATUS_BADGES.idle;

  // Build a detail string for the badge
  let detail = "";
  if (swarmStatus === "executing" && dag) {
    const completed = dag.subtasks.filter((s) => s.status === "completed").length;
    const total = dag.subtasks.length;
    detail = `(${completed}/${total} tasks)`;
  }

  const handleSubmit = () => {
    const trimmed = input.trim();
    if (!trimmed || isRunning) return;
    onStartSwarm(trimmed);
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSubmit();
    }
  };

  return (
    <div className="w-full">
      <div className="flex items-center gap-3">
        <div className="flex-1 relative">
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            disabled={isRunning}
            placeholder="Describe the feature you want to build..."
            className={cn(
              "w-full rounded-lg border border-border bg-card px-4 py-3 text-sm text-foreground",
              "placeholder:text-muted-foreground",
              "focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:border-transparent",
              "disabled:opacity-60 disabled:cursor-not-allowed",
              "transition-all"
            )}
          />
          {isRunning && (
            <div className="absolute right-3 top-1/2 -translate-y-1/2">
              <span className="inline-block w-4 h-4 border-2 border-indigo-500 border-t-transparent rounded-full animate-spin" />
            </div>
          )}
        </div>

        {isRunning ? (
          <button
            onClick={onCancel}
            className="shrink-0 px-5 py-3 rounded-lg border border-red-500/30 bg-red-500/10 text-red-400 text-sm font-medium hover:bg-red-500/20 transition-colors"
          >
            Cancel
          </button>
        ) : (
          <button
            onClick={handleSubmit}
            disabled={!input.trim()}
            className={cn(
              "shrink-0 px-5 py-3 rounded-lg text-sm font-medium transition-all",
              "bg-indigo-600 text-white hover:bg-indigo-500",
              "disabled:opacity-40 disabled:cursor-not-allowed disabled:hover:bg-indigo-600"
            )}
          >
            {"\uD83D\uDE80"} Launch Swarm
          </button>
        )}
      </div>

      {/* Status badge */}
      <div className="mt-2 flex items-center gap-2">
        <span
          className={cn(
            "inline-flex items-center gap-1.5 text-xs font-medium",
            badge.color
          )}
        >
          {isRunning && (
            <span className="h-1.5 w-1.5 rounded-full bg-current animate-pulse" />
          )}
          {badge.label} {detail}
        </span>
      </div>
    </div>
  );
}
