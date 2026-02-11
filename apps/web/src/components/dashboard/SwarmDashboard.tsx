"use client";

import { useState, useEffect, useCallback } from "react";
import { useSession } from "next-auth/react";
import * as Tabs from "@radix-ui/react-tabs";
import { cn } from "@/lib/utils";
import { useSwarmSocket } from "@/hooks/useSwarmSocket";
import { useSwarmStore } from "@/stores/swarmStore";
import { api, type Repository } from "@/lib/api";

import DAGVisualizer from "./DAGVisualizer";
import AgentReasoningStream from "./AgentReasoningStream";
import ToolCallLog from "./ToolCallLog";
import CodeDiffViewer from "./CodeDiffViewer";
import HumanApprovalModal from "./HumanApprovalModal";
import FeatureInput from "./FeatureInput";
import SwarmTimeline from "./SwarmTimeline";
import ElapsedTimer from "./ElapsedTimer";
import CompletionCard from "./CompletionCard";

const CONNECTION_STATUS: Record<string, { label: string; color: string }> = {
  connected: { label: "Connected", color: "bg-emerald-500" },
  connecting: { label: "Connecting", color: "bg-amber-500" },
  disconnected: { label: "Disconnected", color: "bg-red-500" },
};

interface SwarmDashboardProps {
  repoId?: string;
}

export default function SwarmDashboard({ repoId }: SwarmDashboardProps) {
  const { startSwarm, sendApproval, cancelSwarm } = useSwarmSocket();
  const { data: session } = useSession();
  const connectionStatus = useSwarmStore((s) => s.connectionStatus);
  const [detailTab, setDetailTab] = useState("reasoning");
  const [repo, setRepo] = useState<Repository | null>(null);

  const isGitHub = repoId != null && repoId !== "local";

  // Fetch repo details when repoId is a GitHub repo
  useEffect(() => {
    if (!isGitHub) return;
    api.repos.get(repoId).then(setRepo).catch(() => setRepo(null));
  }, [repoId, isGitHub]);

  // Wrap startSwarm to include GitHub context when applicable
  const handleStartSwarm = useCallback(
    (featureRequest: string) => {
      if (isGitHub && repo && (session as any)?.accessToken) {
        startSwarm(featureRequest, {
          mode: "github",
          github_owner: repo.owner,
          github_repo: repo.name,
          github_access_token: (session as any).accessToken,
          github_branch: repo.default_branch,
        });
      } else {
        startSwarm(featureRequest);
      }
    },
    [isGitHub, repo, session, startSwarm]
  );

  const conn = CONNECTION_STATUS[connectionStatus] || CONNECTION_STATUS.disconnected;

  return (
    <div className="flex flex-col h-screen bg-dashboard-gradient text-foreground overflow-hidden">
      {/* ── Header ────────────────────────────────────────────────── */}
      <header className="flex items-center justify-between px-6 py-3 border-b border-border shrink-0">
        <div className="flex items-center gap-3">
          <h1 className="text-lg font-bold tracking-tight">DevSwarm</h1>
          <span className="text-muted-foreground text-sm">{"\uD83D\uDC1D"}</span>
        </div>
        <div className="flex items-center gap-3 text-xs text-muted-foreground">
          <ElapsedTimer />
          <div className="flex items-center gap-2">
            <span className={cn("h-2 w-2 rounded-full", conn.color)} />
            {conn.label}
          </div>
        </div>
      </header>

      {/* ── Feature Input ─────────────────────────────────────────── */}
      <div className="px-6 py-4 border-b border-border shrink-0">
        <FeatureInput onStartSwarm={handleStartSwarm} onCancel={cancelSwarm} />
      </div>

      {/* ── Completion Card (shown when done) ──────────────────────── */}
      <CompletionCard />

      {/* ── Main Content ──────────────────────────────────────────── */}
      <div className="flex-1 flex flex-col lg:flex-row overflow-hidden min-h-0">
        {/* Left: DAG Visualizer */}
        <div className="lg:w-[55%] w-full h-1/2 lg:h-full border-b lg:border-b-0 lg:border-r border-border">
          <DAGVisualizer />
        </div>

        {/* Right: Agent Detail Panel */}
        <div className="lg:w-[45%] w-full h-1/2 lg:h-full flex flex-col overflow-hidden">
          <Tabs.Root
            value={detailTab}
            onValueChange={setDetailTab}
            className="flex flex-col h-full"
          >
            <Tabs.List className="flex shrink-0 border-b border-border">
              <Tabs.Trigger
                value="reasoning"
                className={cn(
                  "px-4 py-2 text-xs font-medium border-b-2 transition-colors",
                  detailTab === "reasoning"
                    ? "border-indigo-500 text-indigo-300"
                    : "border-transparent text-muted-foreground hover:text-foreground"
                )}
              >
                Reasoning
              </Tabs.Trigger>
              <Tabs.Trigger
                value="tools"
                className={cn(
                  "px-4 py-2 text-xs font-medium border-b-2 transition-colors",
                  detailTab === "tools"
                    ? "border-indigo-500 text-indigo-300"
                    : "border-transparent text-muted-foreground hover:text-foreground"
                )}
              >
                Activity
              </Tabs.Trigger>
              <Tabs.Trigger
                value="diffs"
                className={cn(
                  "px-4 py-2 text-xs font-medium border-b-2 transition-colors",
                  detailTab === "diffs"
                    ? "border-indigo-500 text-indigo-300"
                    : "border-transparent text-muted-foreground hover:text-foreground"
                )}
              >
                Code Diffs
              </Tabs.Trigger>
            </Tabs.List>

            <Tabs.Content value="reasoning" className="flex-1 overflow-hidden">
              <AgentReasoningStream />
            </Tabs.Content>
            <Tabs.Content value="tools" className="flex-1 overflow-hidden">
              <ToolCallLog />
            </Tabs.Content>
            <Tabs.Content value="diffs" className="flex-1 overflow-hidden">
              <CodeDiffViewer />
            </Tabs.Content>
          </Tabs.Root>
        </div>
      </div>

      {/* ── Swarm Timeline ────────────────────────────────────────── */}
      <div className="border-t border-border shrink-0">
        <SwarmTimeline />
      </div>

      {/* ── Human Approval Modal ──────────────────────────────────── */}
      <HumanApprovalModal onApprove={sendApproval} />
    </div>
  );
}
