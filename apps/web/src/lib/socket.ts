import { io, Socket } from "socket.io-client";
import type { AgentEvent } from "@/lib/types";
import { useSwarmStore } from "@/stores/swarmStore";

const SOCKET_URL =
  process.env.NEXT_PUBLIC_SOCKET_URL || "http://localhost:8000";

let socket: Socket | null = null;

/**
 * Get or create the singleton Socket.IO connection.
 *
 * All server events arrive on the single `"swarm_event"` channel and are
 * routed through the Zustand store's `handleEvent`.
 */
export function getSocket(): Socket {
  if (socket) return socket;

  const store = useSwarmStore.getState();
  store.setConnectionStatus("connecting");

  socket = io(SOCKET_URL, {
    transports: ["websocket", "polling"],
    reconnection: true,
    reconnectionAttempts: 10,
    reconnectionDelay: 1000,
  });

  // ── Connection lifecycle ───────────────────────────────────────────

  socket.on("connect", () => {
    console.log("[socket] connected:", socket?.id);
    const s = useSwarmStore.getState();
    s.setConnectionStatus("connected");
    s._setSocket(socket);
  });

  socket.on("disconnect", (reason) => {
    console.log("[socket] disconnected:", reason);
    useSwarmStore.getState().setConnectionStatus("disconnected");
  });

  socket.on("connect_error", (err) => {
    console.error("[socket] connection error:", err.message);
    useSwarmStore.getState().setConnectionStatus("disconnected");
  });

  // ── Single event channel ───────────────────────────────────────────

  socket.on("swarm_event", (event: AgentEvent) => {
    useSwarmStore.getState().handleEvent(event);
  });

  return socket;
}

/**
 * Tear down the socket (e.g. on page unload).
 */
export function disconnectSocket(): void {
  if (socket) {
    socket.disconnect();
    socket = null;
  }
}
