"use client";

import { useEffect, useState } from "react";
import { useDaemonStore } from "@/stores/daemonStore";
import { api } from "@/lib/api";
import type { RepoEventItem } from "@/lib/types";

interface Props {
  repoId?: string;
}

/**
 * Shows pending triage events that need human approval.
 * Approve → dispatches to the LangGraph swarm. Reject → discards.
 */
export default function ApprovalQueue({ repoId }: Props) {
  const pendingApprovals = useDaemonStore((s) => s.pendingApprovals);
  const removePendingApproval = useDaemonStore(
    (s) => s.removePendingApproval
  );
  const fetchPendingApprovals = useDaemonStore(
    (s) => s.fetchPendingApprovals
  );
  const [actionInProgress, setActionInProgress] = useState<string | null>(
    null
  );

  useEffect(() => {
    fetchPendingApprovals();
  }, [fetchPendingApprovals]);

  const filtered = repoId
    ? pendingApprovals.filter((e) => e.repository_id === repoId)
    : pendingApprovals;

  const handleApprove = async (event: RepoEventItem) => {
    setActionInProgress(event.id);
    try {
      await api.events.approve(event.id);
      removePendingApproval(event.id);
    } catch {
      // Silently ignore — backend may not be running
    } finally {
      setActionInProgress(null);
    }
  };

  const handleReject = async (event: RepoEventItem) => {
    setActionInProgress(event.id);
    try {
      await api.events.reject(event.id);
      removePendingApproval(event.id);
    } catch {
      // Silently ignore
    } finally {
      setActionInProgress(null);
    }
  };

  if (filtered.length === 0) {
    return (
      <div className="p-6 text-center">
        <p className="text-sm text-muted-foreground">
          No pending approvals
        </p>
        <p className="text-xs text-muted-foreground mt-1">
          Events that need human review will appear here.
        </p>
      </div>
    );
  }

  return (
    <div className="p-4 space-y-3">
      <div className="flex items-center justify-between mb-2">
        <h3 className="text-sm font-semibold">
          Pending Approvals ({filtered.length})
        </h3>
      </div>

      {filtered.map((event) => (
        <div
          key={event.id}
          className="p-4 rounded-lg border border-border bg-card space-y-3"
        >
          {/* Header */}
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-center gap-2 min-w-0">
              <SourceIcon source={event.source} />
              <div className="min-w-0">
                <p className="text-sm font-medium truncate">{event.title}</p>
                <p className="text-xs text-muted-foreground">
                  {event.source.toUpperCase()} &middot;{" "}
                  {new Date(event.created_at).toLocaleString()}
                </p>
              </div>
            </div>
            {event.external_url && (
              <a
                href={event.external_url}
                target="_blank"
                rel="noopener noreferrer"
                className="text-xs text-indigo-400 hover:text-indigo-300 shrink-0"
              >
                View on GitHub
              </a>
            )}
          </div>

          {/* Triage info */}
          {event.triage_decision && (
            <div className="flex items-center gap-2 flex-wrap">
              <TriageBadge decision={event.triage_decision} />
              {event.triage_confidence != null && (
                <ConfidenceBar confidence={event.triage_confidence} />
              )}
              {event.triage_category && (
                <span className="text-[10px] px-1.5 py-0.5 rounded bg-zinc-800 text-zinc-400 border border-zinc-700">
                  {event.triage_category}
                </span>
              )}
              {event.triage_estimated_size && (
                <span className="text-[10px] px-1.5 py-0.5 rounded bg-zinc-800 text-zinc-400 border border-zinc-700">
                  {event.triage_estimated_size}
                </span>
              )}
            </div>
          )}

          {/* Reasoning */}
          {event.triage_reasoning && (
            <p className="text-xs text-muted-foreground leading-relaxed">
              {event.triage_reasoning}
            </p>
          )}

          {/* Actions */}
          <div className="flex items-center gap-2 pt-1">
            <button
              onClick={() => handleApprove(event)}
              disabled={actionInProgress === event.id}
              className="px-3 py-1.5 text-xs font-medium rounded-md bg-emerald-600 text-white hover:bg-emerald-500 disabled:opacity-50 transition-colors"
            >
              Approve & Fix
            </button>
            <button
              onClick={() => handleReject(event)}
              disabled={actionInProgress === event.id}
              className="px-3 py-1.5 text-xs font-medium rounded-md bg-red-600/20 text-red-400 border border-red-500/20 hover:bg-red-600/30 disabled:opacity-50 transition-colors"
            >
              Reject
            </button>
          </div>
        </div>
      ))}
    </div>
  );
}

/* ── Sub-components ────────────────────────────────────────────────────────── */

function SourceIcon({ source }: { source: "ci" | "issue" | "pr" }) {
  const config = {
    ci: { label: "CI", color: "text-red-400 bg-red-500/15 border-red-500/20" },
    issue: {
      label: "ISS",
      color: "text-blue-400 bg-blue-500/15 border-blue-500/20",
    },
    pr: {
      label: "PR",
      color: "text-purple-400 bg-purple-500/15 border-purple-500/20",
    },
  }[source];

  return (
    <span
      className={`shrink-0 inline-flex items-center justify-center h-7 w-7 rounded text-[10px] font-bold border ${config.color}`}
    >
      {config.label}
    </span>
  );
}

function TriageBadge({ decision }: { decision: string }) {
  const styles: Record<string, string> = {
    auto_fix: "bg-emerald-500/15 text-emerald-400 border-emerald-500/20",
    needs_approval: "bg-amber-500/15 text-amber-400 border-amber-500/20",
    skip: "bg-zinc-800 text-zinc-400 border-zinc-700",
    too_complex: "bg-red-500/15 text-red-400 border-red-500/20",
  };

  return (
    <span
      className={`text-[10px] px-1.5 py-0.5 rounded font-medium border ${
        styles[decision] ?? styles.skip
      }`}
    >
      {decision.replace("_", " ")}
    </span>
  );
}

function ConfidenceBar({ confidence }: { confidence: number }) {
  const pct = Math.round(confidence * 100);
  const color =
    pct >= 80
      ? "bg-emerald-400"
      : pct >= 50
      ? "bg-amber-400"
      : "bg-red-400";

  return (
    <div className="flex items-center gap-1.5">
      <div className="w-16 h-1.5 rounded-full bg-zinc-800 overflow-hidden">
        <div
          className={`h-full rounded-full ${color}`}
          style={{ width: `${pct}%` }}
        />
      </div>
      <span className="text-[10px] text-muted-foreground">{pct}%</span>
    </div>
  );
}
