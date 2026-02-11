"use client";

import { useEffect, useRef, useCallback } from "react";
import { io, Socket } from "socket.io-client";
import type { AgentEvent, RepoEventItem } from "@/lib/types";
import { useSwarmStore } from "@/stores/swarmStore";
import { useDaemonStore } from "@/stores/daemonStore";

const SOCKET_URL =
  process.env.NEXT_PUBLIC_SOCKET_URL || "http://localhost:8000";

/**
 * Top-level hook that owns the Socket.IO connection.
 *
 * Use once in SwarmDashboard — all other components read from Zustand.
 */
export function useSwarmSocket() {
  const socketRef = useRef<Socket | null>(null);

  const setConnectionStatus = useSwarmStore((s) => s.setConnectionStatus);
  const handleEvent = useSwarmStore((s) => s.handleEvent);
  const _setSocket = useSwarmStore((s) => s._setSocket);

  // ── Connect on mount ───────────────────────────────────────────────

  useEffect(() => {
    setConnectionStatus("connecting");

    const socket = io(SOCKET_URL, {
      transports: ["websocket", "polling"],
      reconnection: true,
      reconnectionAttempts: 20,
      reconnectionDelay: 1000,
      reconnectionDelayMax: 5000,
    });

    socketRef.current = socket;
    _setSocket(socket);

    socket.on("connect", () => {
      setConnectionStatus("connected");
    });

    socket.on("disconnect", () => {
      setConnectionStatus("disconnected");
    });

    socket.on("connect_error", () => {
      setConnectionStatus("disconnected");
    });

    socket.on("swarm_event", (event: AgentEvent) => {
      handleEvent(event);

      // Route daemon-specific events to the daemon store
      const daemonStore = useDaemonStore.getState();
      if (event.event_type === "daemon_started") {
        daemonStore.setStatus({
          is_running: true,
          started_at: event.timestamp,
          last_poll_at: null,
          repos_watched: 0,
          total_events_today: 0,
          error_message: null,
        });
      } else if (event.event_type === "daemon_stopped") {
        daemonStore.setStatus({
          is_running: false,
          started_at: null,
          last_poll_at: daemonStore.status?.last_poll_at ?? null,
          repos_watched: 0,
          total_events_today: daemonStore.status?.total_events_today ?? 0,
          error_message: null,
        });
      } else if (event.event_type === "daemon_event") {
        const data = event.data as Record<string, unknown>;
        daemonStore.addEvent({
          id: (data.event_id as string) ?? event.timestamp,
          repository_id: (data.repo_id as string) ?? "",
          source: (data.source as "ci" | "issue" | "pr") ?? "ci",
          event_type: (data.event_type as string) ?? "",
          title: (data.title as string) ?? event.message,
          external_url: (data.external_url as string) ?? null,
          status: (data.decision as string) ?? "triaged",
          triage_decision: (data.triage_decision as string) ?? null,
          triage_confidence: (data.triage_confidence as number) ?? null,
          triage_reasoning: (data.triage_reasoning as string) ?? null,
          triage_category: (data.triage_category as string) ?? null,
          triage_estimated_size: null,
          created_at: event.timestamp,
        });
      } else if (event.event_type === "daemon_approval_needed") {
        const data = event.data as Record<string, unknown>;
        daemonStore.addPendingApproval({
          id: (data.event_id as string) ?? event.timestamp,
          repository_id: (data.repo_id as string) ?? "",
          source: (data.source as "ci" | "issue" | "pr") ?? "ci",
          event_type: "",
          title: (data.title as string) ?? event.message,
          external_url: (data.external_url as string) ?? null,
          status: "pending_approval",
          triage_decision: (data.decision as string) ?? null,
          triage_confidence: (data.confidence as number) ?? null,
          triage_reasoning: (data.reasoning as string) ?? null,
          triage_category: (data.category as string) ?? null,
          triage_estimated_size: (data.estimated_size as string) ?? null,
          created_at: event.timestamp,
        });
      }
    });

    return () => {
      socket.disconnect();
      socketRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // ── Actions ────────────────────────────────────────────────────────

  const startSwarm = useCallback(
    (
      featureRequest: string,
      opts?: {
        mode?: "local" | "github";
        github_owner?: string;
        github_repo?: string;
        github_access_token?: string;
        github_branch?: string;
      }
    ) => {
      const socket = socketRef.current;
      if (!socket?.connected) return;

      // Reset store for new run
      useSwarmStore.getState().reset();
      useSwarmStore.getState()._setSocket(socket);
      useSwarmStore.getState().setConnectionStatus("connected");

      useSwarmStore.setState({ swarmStatus: "planning" });
      socket.emit("start_swarm", {
        feature_request: featureRequest,
        mode: opts?.mode ?? "local",
        github_owner: opts?.github_owner,
        github_repo: opts?.github_repo,
        github_access_token: opts?.github_access_token,
        github_branch: opts?.github_branch,
      });
    },
    []
  );

  const sendApproval = useCallback(
    (approved: boolean, feedback?: string) => {
      const socket = socketRef.current;
      if (!socket?.connected) return;
      socket.emit("human_approval", { approved, feedback: feedback ?? "" });
      useSwarmStore.setState({ humanApprovalRequest: null });
    },
    []
  );

  const cancelSwarm = useCallback(() => {
    const socket = socketRef.current;
    if (!socket?.connected) return;
    socket.emit("cancel_swarm", {});
  }, []);

  return { startSwarm, sendApproval, cancelSwarm };
}
