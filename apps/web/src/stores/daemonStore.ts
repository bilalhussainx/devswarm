/**
 * Zustand store for daemon state — separate from swarmStore.
 *
 * Daemon state is global/persistent (across sessions) while swarm state
 * is per-session/ephemeral. Keeping them separate avoids coupling.
 */

import { create } from "zustand";
import type { DaemonStatus, RepoEventItem } from "@/lib/types";
import { api } from "@/lib/api";

interface DaemonStore {
  // State
  status: DaemonStatus | null;
  events: RepoEventItem[];
  pendingApprovals: RepoEventItem[];
  loading: boolean;

  // Actions
  setStatus: (status: DaemonStatus) => void;
  addEvent: (event: RepoEventItem) => void;
  addPendingApproval: (event: RepoEventItem) => void;
  removePendingApproval: (eventId: string) => void;
  setEvents: (events: RepoEventItem[]) => void;
  setPendingApprovals: (events: RepoEventItem[]) => void;

  // Async fetchers
  fetchStatus: () => Promise<void>;
  fetchEvents: (opts?: { repository_id?: string }) => Promise<void>;
  fetchPendingApprovals: () => Promise<void>;
}

export const useDaemonStore = create<DaemonStore>((set, get) => ({
  status: null,
  events: [],
  pendingApprovals: [],
  loading: false,

  setStatus: (status) => set({ status }),

  addEvent: (event) =>
    set((s) => ({
      events: [event, ...s.events].slice(0, 100),
    })),

  addPendingApproval: (event) =>
    set((s) => ({
      pendingApprovals: [event, ...s.pendingApprovals],
    })),

  removePendingApproval: (eventId) =>
    set((s) => ({
      pendingApprovals: s.pendingApprovals.filter((e) => e.id !== eventId),
    })),

  setEvents: (events) => set({ events }),

  setPendingApprovals: (events) => set({ pendingApprovals: events }),

  fetchStatus: async () => {
    try {
      const status = await api.daemon.status();
      set({ status });
    } catch {
      // Backend may not be running
    }
  },

  fetchEvents: async (opts) => {
    try {
      set({ loading: true });
      const events = await api.events.list(opts);
      set({ events, loading: false });
    } catch {
      set({ loading: false });
    }
  },

  fetchPendingApprovals: async () => {
    try {
      const approvals = await api.events.pending();
      set({ pendingApprovals: approvals });
    } catch {
      // Backend may not be running
    }
  },
}));
