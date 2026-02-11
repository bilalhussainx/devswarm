"use client";

import { cn } from "@/lib/utils";
import { useSwarmStore } from "@/stores/swarmStore";

interface Phase {
  key: string;
  label: string;
  icon: string;
}

const PHASES: Phase[] = [
  { key: "planning", label: "Plan", icon: "\uD83E\uDDE0" },
  { key: "coding", label: "Code", icon: "\u26A1" },
  { key: "reviewing", label: "Review", icon: "\uD83D\uDD0D" },
  { key: "testing", label: "Test", icon: "\uD83E\uDDEA" },
  { key: "integrating", label: "Integrate", icon: "\uD83D\uDD27" },
];

const PHASE_ORDER = PHASES.map((p) => p.key);

function getPhaseStatus(
  phaseKey: string,
  currentPhase: string,
  swarmStatus: string
): "pending" | "active" | "completed" | "failed" {
  if (swarmStatus === "idle") return "pending";

  const currentIdx = PHASE_ORDER.indexOf(currentPhase);
  const phaseIdx = PHASE_ORDER.indexOf(phaseKey);

  // "completed" and "failed" are terminal states
  if (swarmStatus === "completed") {
    return "completed";
  }
  if (swarmStatus === "failed") {
    if (phaseIdx < currentIdx) return "completed";
    if (phaseIdx === currentIdx) return "failed";
    return "pending";
  }

  if (phaseIdx < currentIdx) return "completed";
  if (phaseIdx === currentIdx) return "active";
  return "pending";
}

export default function SwarmTimeline() {
  const swarmStatus = useSwarmStore((s) => s.swarmStatus);
  const dag = useSwarmStore((s) => s.dag);

  // Map swarmStatus to phase key
  let currentPhase = "planning";
  if (swarmStatus === "executing") currentPhase = "coding";
  else if (swarmStatus === "reviewing") currentPhase = "reviewing";
  else if (swarmStatus === "completed") currentPhase = "integrating";
  else if (swarmStatus === "failed") currentPhase = "coding"; // approximate

  // Build phase details
  function getDetail(phaseKey: string): string {
    if (!dag) return "";
    switch (phaseKey) {
      case "planning":
        return dag ? `${dag.subtasks.length} subtasks` : "";
      case "coding": {
        const completed = dag.subtasks.filter(
          (s) => s.agent_type === "coder" && s.status === "completed"
        ).length;
        const total = dag.subtasks.filter((s) => s.agent_type === "coder").length;
        return total > 0 ? `${completed}/${total} done` : "";
      }
      case "reviewing": {
        const reviewTasks = dag.subtasks.filter((s) => s.agent_type === "reviewer");
        return reviewTasks.length > 0 ? `${reviewTasks.length} reviews` : "";
      }
      default:
        return "";
    }
  }

  return (
    <div className="flex items-center justify-center gap-1 px-4 py-3 overflow-x-auto">
      {PHASES.map((phase, i) => {
        const status = getPhaseStatus(phase.key, currentPhase, swarmStatus);

        return (
          <div key={phase.key} className="flex items-center">
            {/* Phase node */}
            <div
              className={cn(
                "flex items-center gap-2 px-3 py-1.5 rounded-full border text-xs font-medium transition-all duration-500",
                status === "pending" &&
                  "border-zinc-700 bg-zinc-800/50 text-zinc-500",
                status === "active" &&
                  "border-indigo-500 bg-indigo-500/10 text-indigo-300 glow-indigo",
                status === "completed" &&
                  "border-emerald-500/50 bg-emerald-500/10 text-emerald-400",
                status === "failed" &&
                  "border-red-500/50 bg-red-500/10 text-red-400"
              )}
            >
              <span>{phase.icon}</span>
              <span>{phase.label}</span>
              {status === "completed" && (
                <span className="text-emerald-400">{"\u2713"}</span>
              )}
              {status === "failed" && (
                <span className="text-red-400">{"\u2717"}</span>
              )}
              {status === "active" && (
                <span className="h-1.5 w-1.5 rounded-full bg-indigo-400 animate-pulse" />
              )}
            </div>

            {/* Detail text */}
            {getDetail(phase.key) && (
              <span className="text-[10px] text-muted-foreground ml-1 hidden sm:inline">
                {getDetail(phase.key)}
              </span>
            )}

            {/* Arrow connector */}
            {i < PHASES.length - 1 && (
              <div
                className={cn(
                  "mx-2 w-6 h-px",
                  status === "completed"
                    ? "bg-emerald-500/50"
                    : "bg-zinc-700"
                )}
              />
            )}
          </div>
        );
      })}
    </div>
  );
}
