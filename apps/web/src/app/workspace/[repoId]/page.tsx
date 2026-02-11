"use client";

import dynamic from "next/dynamic";
import { useParams } from "next/navigation";
import Link from "next/link";
import * as Tabs from "@radix-ui/react-tabs";
import ActivityFeed from "@/components/dashboard/ActivityFeed";
import ApprovalQueue from "@/components/dashboard/ApprovalQueue";
import WatchConfigPanel from "@/components/dashboard/WatchConfigPanel";
import { useDaemonStore } from "@/stores/daemonStore";

// Dynamic import — Socket.IO and ReactFlow require browser APIs
const SwarmDashboard = dynamic(
  () => import("@/components/dashboard/SwarmDashboard"),
  { ssr: false }
);

export default function WorkspacePage() {
  const params = useParams();
  const repoId = params.repoId as string;
  const isLocal = repoId === "local";
  const pendingCount = useDaemonStore((s) =>
    s.pendingApprovals.filter((e) => e.repository_id === repoId).length
  );

  return (
    <div className="flex flex-col h-screen">
      {/* Thin workspace header with back link */}
      <div className="flex items-center gap-4 px-4 py-2 border-b border-border bg-card shrink-0">
        <Link
          href="/dashboard"
          className="text-xs text-muted-foreground hover:text-foreground transition-colors"
        >
          &larr; Dashboard
        </Link>
        <span className="text-xs text-muted-foreground">|</span>
        <span className="text-xs font-medium">
          {isLocal ? "Local Demo Repo" : `Repository: ${repoId}`}
        </span>
        {!isLocal && (
          <span className="text-[10px] px-1.5 py-0.5 rounded bg-indigo-500/20 text-indigo-300">
            GitHub
          </span>
        )}
      </div>

      {/* Tabbed layout */}
      <Tabs.Root defaultValue="swarm" className="flex flex-col flex-1 overflow-hidden">
        <Tabs.List className="flex items-center gap-1 px-4 py-1.5 border-b border-border bg-card shrink-0">
          <TabTrigger value="swarm">Swarm</TabTrigger>
          <TabTrigger value="activity">Activity</TabTrigger>
          <TabTrigger value="approvals">
            Approvals
            {pendingCount > 0 && (
              <span className="ml-1.5 inline-flex items-center justify-center h-4 min-w-[16px] px-1 rounded-full text-[9px] font-bold bg-amber-500/20 text-amber-400">
                {pendingCount}
              </span>
            )}
          </TabTrigger>
          {!isLocal && <TabTrigger value="config">Config</TabTrigger>}
        </Tabs.List>

        <Tabs.Content value="swarm" className="flex-1 overflow-hidden">
          <SwarmDashboard repoId={repoId} />
        </Tabs.Content>

        <Tabs.Content value="activity" className="flex-1 overflow-hidden">
          <ActivityFeed repoId={isLocal ? undefined : repoId} />
        </Tabs.Content>

        <Tabs.Content value="approvals" className="flex-1 overflow-y-auto">
          <ApprovalQueue repoId={isLocal ? undefined : repoId} />
        </Tabs.Content>

        {!isLocal && (
          <Tabs.Content value="config" className="flex-1 overflow-y-auto">
            <WatchConfigPanel repoId={repoId} />
          </Tabs.Content>
        )}
      </Tabs.Root>
    </div>
  );
}

function TabTrigger({
  value,
  children,
}: {
  value: string;
  children: React.ReactNode;
}) {
  return (
    <Tabs.Trigger
      value={value}
      className="flex items-center px-3 py-1.5 text-xs font-medium rounded-md text-muted-foreground transition-colors data-[state=active]:bg-muted data-[state=active]:text-foreground hover:text-foreground"
    >
      {children}
    </Tabs.Trigger>
  );
}
