"use client";

import { useState, useCallback } from "react";
import { useSession } from "next-auth/react";
import Link from "next/link";
import RepoList from "@/components/dashboard/RepoList";
import AddRepoModal from "@/components/dashboard/AddRepoModal";
import DaemonToggle from "@/components/dashboard/DaemonToggle";
import ModelStatusBadge from "@/components/dashboard/ModelStatusBadge";
import { useDaemonStore } from "@/stores/daemonStore";

export default function DashboardPage() {
  const { data: session, status } = useSession();
  const [modalOpen, setModalOpen] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);
  const pendingCount = useDaemonStore((s) => s.pendingApprovals.length);

  const handleRepoAdded = useCallback(() => {
    setRefreshKey((k) => k + 1);
  }, []);

  if (status === "loading" || !session) {
    return (
      <div className="flex items-center justify-center h-[60vh]">
        <p className="text-muted-foreground">Loading...</p>
      </div>
    );
  }

  return (
    <div className="max-w-5xl mx-auto px-6 py-8">
      {/* Header row */}
      <div className="flex items-center justify-between mb-8">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="text-2xl font-bold">Repositories</h1>
            {pendingCount > 0 && (
              <span className="inline-flex items-center justify-center h-5 min-w-[20px] px-1.5 rounded-full text-[10px] font-bold bg-amber-500/20 text-amber-400 border border-amber-500/30">
                {pendingCount}
              </span>
            )}
          </div>
          <p className="text-sm text-muted-foreground mt-1">
            Select a repository to start an AI agent swarm
          </p>
        </div>
        <div className="flex items-center gap-3">
          <ModelStatusBadge />
          <DaemonToggle />
          <button
            className="px-4 py-2 text-sm font-medium rounded-md bg-indigo-600 text-white hover:bg-indigo-500 transition-colors"
            onClick={() => setModalOpen(true)}
          >
            + Add Repository
          </button>
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3" key={refreshKey}>
        {/* Built-in Local Demo Repo Card */}
        <Link
          href="/workspace/local"
          className="group p-5 rounded-lg border border-border bg-card hover:border-indigo-500/50 hover:glow-indigo transition-all"
        >
          <div className="flex items-center gap-3 mb-3">
            <div className="h-8 w-8 rounded-full bg-indigo-500/20 flex items-center justify-center text-indigo-400 text-sm font-bold">
              D
            </div>
            <div>
              <h3 className="font-semibold text-sm group-hover:text-indigo-300 transition-colors">
                Local Demo Repo
              </h3>
              <p className="text-xs text-muted-foreground">local mode</p>
            </div>
          </div>
          <p className="text-xs text-muted-foreground">
            Test the swarm on the built-in demo project. No GitHub connection required.
          </p>
        </Link>

        {/* Connected GitHub repos */}
        <RepoList />
      </div>

      <AddRepoModal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        onAdded={handleRepoAdded}
      />
    </div>
  );
}
