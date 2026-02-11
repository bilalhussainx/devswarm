"use client";

import { useEffect } from "react";
import { useDaemonStore } from "@/stores/daemonStore";
import { api } from "@/lib/api";

/**
 * Start/stop daemon toggle with status indicator.
 * Shows: running status, last poll time, repos watched count.
 */
export default function DaemonToggle() {
  const status = useDaemonStore((s) => s.status);
  const fetchStatus = useDaemonStore((s) => s.fetchStatus);

  useEffect(() => {
    fetchStatus();
    const interval = setInterval(fetchStatus, 15000); // Poll every 15s
    return () => clearInterval(interval);
  }, [fetchStatus]);

  const handleToggle = async () => {
    try {
      if (status?.is_running) {
        await api.daemon.stop();
      } else {
        await api.daemon.start();
      }
      await fetchStatus();
    } catch {
      // Backend may not be running
    }
  };

  const isRunning = status?.is_running ?? false;

  const formatTime = (iso: string | null) => {
    if (!iso) return null;
    const d = new Date(iso);
    const now = new Date();
    const diffMs = now.getTime() - d.getTime();
    const diffMins = Math.floor(diffMs / 60000);
    if (diffMins < 1) return "just now";
    if (diffMins < 60) return `${diffMins}m ago`;
    return `${Math.floor(diffMins / 60)}h ago`;
  };

  return (
    <div className="flex items-center gap-3">
      <button
        onClick={handleToggle}
        className={`flex items-center gap-2 px-3 py-1.5 text-xs font-medium rounded-md border transition-colors ${
          isRunning
            ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-400 hover:bg-emerald-500/20"
            : "border-border bg-card text-muted-foreground hover:bg-muted"
        }`}
      >
        <span
          className={`h-2 w-2 rounded-full ${
            isRunning ? "bg-emerald-400 animate-pulse" : "bg-red-400"
          }`}
        />
        {isRunning ? "Daemon Running" : "Daemon Stopped"}
      </button>

      {status && isRunning && (
        <div className="flex items-center gap-2 text-[10px] text-muted-foreground">
          {status.repos_watched > 0 && (
            <span>{status.repos_watched} repos</span>
          )}
          {status.total_events_today > 0 && (
            <span>{status.total_events_today} events today</span>
          )}
          {status.last_poll_at && (
            <span>polled {formatTime(status.last_poll_at)}</span>
          )}
        </div>
      )}
    </div>
  );
}
