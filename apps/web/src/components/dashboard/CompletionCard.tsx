"use client";

import { useSwarmStore } from "@/stores/swarmStore";
import { cn } from "@/lib/utils";

export default function CompletionCard() {
  const swarmStatus = useSwarmStore((s) => s.swarmStatus);
  const codeDiffs = useSwarmStore((s) => s.codeDiffs);
  const dag = useSwarmStore((s) => s.dag);
  const events = useSwarmStore((s) => s.events);

  if (swarmStatus !== "completed" && swarmStatus !== "failed") return null;

  const isSuccess = swarmStatus === "completed";
  const filesChanged = new Set(codeDiffs.map((d) => d.file_path)).size;
  const totalTasks = dag?.subtasks.length ?? 0;
  const completedTasks =
    dag?.subtasks.filter((s) => s.status === "completed").length ?? 0;

  // Try to find commit hash from integration event
  const integrationEvent = [...events]
    .reverse()
    .find(
      (e) =>
        e.event_type === "swarm_completed" || e.event_type === "swarm_failed"
    );
  const commitHash = integrationEvent?.data?.commit_hash as string | undefined;

  return (
    <div
      className={cn(
        "mx-6 my-4 rounded-lg border p-5",
        isSuccess
          ? "border-emerald-500/30 bg-emerald-500/5"
          : "border-red-500/30 bg-red-500/5"
      )}
    >
      <div className="flex items-center gap-3 mb-3">
        <span className="text-2xl">{isSuccess ? "\u2705" : "\u274C"}</span>
        <h3
          className={cn(
            "text-sm font-semibold",
            isSuccess ? "text-emerald-400" : "text-red-400"
          )}
        >
          {isSuccess ? "Swarm Completed Successfully" : "Swarm Failed"}
        </h3>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 text-xs">
        <div>
          <span className="text-muted-foreground block">Tasks</span>
          <span className="text-foreground font-medium">
            {completedTasks}/{totalTasks}
          </span>
        </div>
        <div>
          <span className="text-muted-foreground block">Files Changed</span>
          <span className="text-foreground font-medium">{filesChanged}</span>
        </div>
        <div>
          <span className="text-muted-foreground block">Code Diffs</span>
          <span className="text-foreground font-medium">
            {codeDiffs.length}
          </span>
        </div>
        {commitHash && (
          <div>
            <span className="text-muted-foreground block">Commit</span>
            <span className="text-foreground font-mono font-medium">
              {commitHash.slice(0, 7)}
            </span>
          </div>
        )}
      </div>
    </div>
  );
}
