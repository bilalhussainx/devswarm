"use client";

import { useEffect, useRef } from "react";
import { useDaemonStore } from "@/stores/daemonStore";
import type { RepoEventItem } from "@/lib/types";

interface Props {
  repoId?: string;
}

/**
 * Real-time scrollable feed of daemon events.
 * Auto-scrolls to bottom unless user has scrolled up.
 */
export default function ActivityFeed({ repoId }: Props) {
  const events = useDaemonStore((s) => s.events);
  const fetchEvents = useDaemonStore((s) => s.fetchEvents);
  const loading = useDaemonStore((s) => s.loading);

  const listRef = useRef<HTMLDivElement>(null);
  const autoScrollRef = useRef(true);

  useEffect(() => {
    fetchEvents(repoId ? { repository_id: repoId } : undefined);
  }, [fetchEvents, repoId]);

  // Auto-scroll when new events arrive
  useEffect(() => {
    if (autoScrollRef.current && listRef.current) {
      listRef.current.scrollTop = 0; // Newest first, so scroll to top
    }
  }, [events.length]);

  const handleScroll = () => {
    if (!listRef.current) return;
    // If user is near top (within 50px), re-enable auto-scroll
    autoScrollRef.current = listRef.current.scrollTop < 50;
  };

  const filtered = repoId
    ? events.filter((e) => e.repository_id === repoId)
    : events;

  if (loading && filtered.length === 0) {
    return (
      <div className="p-6 text-center text-sm text-muted-foreground">
        Loading events...
      </div>
    );
  }

  if (filtered.length === 0) {
    return (
      <div className="p-6 text-center">
        <p className="text-sm text-muted-foreground">No events yet</p>
        <p className="text-xs text-muted-foreground mt-1">
          Events from the daemon will appear here in real-time.
        </p>
      </div>
    );
  }

  return (
    <div
      ref={listRef}
      onScroll={handleScroll}
      className="h-full overflow-y-auto"
    >
      <div className="p-4 space-y-2">
        {filtered.map((event) => (
          <EventCard key={event.id} event={event} />
        ))}
      </div>
    </div>
  );
}

function EventCard({ event }: { event: RepoEventItem }) {
  const sourceStyle = {
    ci: "border-l-red-500",
    issue: "border-l-blue-500",
    pr: "border-l-purple-500",
  }[event.source];

  const sourceLabel = {
    ci: "CI",
    issue: "Issue",
    pr: "PR",
  }[event.source];

  const statusStyle: Record<string, string> = {
    triaged: "text-zinc-400",
    pending_approval: "text-amber-400",
    approved: "text-emerald-400",
    rejected: "text-red-400",
    processing: "text-indigo-400",
    completed: "text-emerald-400",
    failed: "text-red-400",
    skipped: "text-zinc-500",
    rate_limited: "text-amber-400",
  };

  const decisionStyle: Record<string, string> = {
    auto_fix: "bg-emerald-500/15 text-emerald-400 border-emerald-500/20",
    needs_approval: "bg-amber-500/15 text-amber-400 border-amber-500/20",
    skip: "bg-zinc-800 text-zinc-400 border-zinc-700",
    too_complex: "bg-red-500/15 text-red-400 border-red-500/20",
  };

  const timeAgo = formatRelativeTime(event.created_at);

  return (
    <div
      className={`p-3 rounded-md border border-border bg-card/50 border-l-2 ${sourceStyle}`}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2 mb-1">
            <span className="text-[10px] font-bold uppercase text-muted-foreground">
              {sourceLabel}
            </span>
            {event.triage_decision && (
              <span
                className={`text-[10px] px-1.5 py-0.5 rounded font-medium border ${
                  decisionStyle[event.triage_decision] ?? decisionStyle.skip
                }`}
              >
                {event.triage_decision.replace("_", " ")}
              </span>
            )}
            {event.triage_confidence != null && (
              <span className="text-[10px] text-muted-foreground">
                {Math.round(event.triage_confidence * 100)}%
              </span>
            )}
            <span
              className={`text-[10px] ${
                statusStyle[event.status] ?? "text-zinc-400"
              }`}
            >
              {event.status}
            </span>
          </div>

          <p className="text-sm truncate">{event.title}</p>

          {event.triage_reasoning && (
            <p className="text-xs text-muted-foreground mt-1 line-clamp-2">
              {event.triage_reasoning}
            </p>
          )}
        </div>

        <div className="flex flex-col items-end gap-1 shrink-0">
          <span className="text-[10px] text-muted-foreground">{timeAgo}</span>
          {event.external_url && (
            <a
              href={event.external_url}
              target="_blank"
              rel="noopener noreferrer"
              className="text-[10px] text-indigo-400 hover:text-indigo-300"
            >
              GitHub
            </a>
          )}
        </div>
      </div>
    </div>
  );
}

function formatRelativeTime(iso: string): string {
  const d = new Date(iso);
  const now = new Date();
  const diffMs = now.getTime() - d.getTime();
  const diffSecs = Math.floor(diffMs / 1000);

  if (diffSecs < 60) return "just now";
  const diffMins = Math.floor(diffSecs / 60);
  if (diffMins < 60) return `${diffMins}m ago`;
  const diffHours = Math.floor(diffMins / 60);
  if (diffHours < 24) return `${diffHours}h ago`;
  const diffDays = Math.floor(diffHours / 24);
  return `${diffDays}d ago`;
}
