import { create } from "zustand";
import type {
  AgentEvent,
  AgentState,
  ApprovalRequest,
  CodeDiff,
  ConnectionStatus,
  SwarmStatus,
  TaskDAG,
  ToolCallEvent,
} from "@/lib/types";

interface SwarmStore {
  // Connection
  connectionStatus: ConnectionStatus;
  setConnectionStatus: (status: ConnectionStatus) => void;

  // Swarm state
  swarmStatus: SwarmStatus;
  dag: TaskDAG | null;
  agents: Map<string, AgentState>;
  events: AgentEvent[];
  toolCalls: ToolCallEvent[];
  codeDiffs: CodeDiff[];
  humanApprovalRequest: ApprovalRequest | null;

  // Selection
  selectedAgentId: string | null;
  selectedTaskId: string | null;
  setSelectedAgentId: (id: string | null) => void;
  setSelectedTaskId: (id: string | null) => void;

  // Actions
  startSwarm: (featureRequest: string) => void;
  handleEvent: (event: AgentEvent) => void;
  approveHumanRequest: (approved: boolean, feedback?: string) => void;
  reset: () => void;

  // Socket reference (set externally by socket provider)
  _socket: any;
  _setSocket: (socket: any) => void;
}

/** Characters of live reasoning kept per agent in the dashboard. */
export const MAX_THINKING_CHARS = 20_000;

/**
 * Keep the last MAX_THINKING_CHARS of a reasoning stream. The cut lands on a
 * line boundary, and if it falls inside a ``` code block the rest of that
 * block is dropped too, so the reasoning view never sees an unmatched fence.
 */
export function trimThinking(text: string): string {
  if (text.length <= MAX_THINKING_CHARS) return text;
  let tail = text.slice(-MAX_THINKING_CHARS);
  const firstNewline = tail.indexOf("\n");
  if (firstNewline !== -1) tail = tail.slice(firstNewline + 1);
  const fences = tail.match(/```/g)?.length ?? 0;
  if (fences % 2 === 1) {
    const close = tail.indexOf("```");
    const lineEnd = tail.indexOf("\n", close);
    tail = lineEnd === -1 ? "" : tail.slice(lineEnd + 1);
  }
  return tail;
}

const initialState = {
  connectionStatus: "disconnected" as ConnectionStatus,
  swarmStatus: "idle" as SwarmStatus,
  dag: null as TaskDAG | null,
  agents: new Map<string, AgentState>(),
  events: [] as AgentEvent[],
  toolCalls: [] as ToolCallEvent[],
  codeDiffs: [] as CodeDiff[],
  humanApprovalRequest: null as ApprovalRequest | null,
  selectedAgentId: null as string | null,
  selectedTaskId: null as string | null,
  _socket: null as any,
};

export const useSwarmStore = create<SwarmStore>((set, get) => ({
  ...initialState,

  setConnectionStatus: (status) => set({ connectionStatus: status }),

  setSelectedAgentId: (id) => set({ selectedAgentId: id }),
  setSelectedTaskId: (id) => set({ selectedTaskId: id }),

  _setSocket: (socket) => set({ _socket: socket }),

  startSwarm: (featureRequest: string) => {
    const { _socket } = get();
    if (!_socket) return;

    set({
      swarmStatus: "planning",
      dag: null,
      agents: new Map(),
      events: [],
      toolCalls: [],
      codeDiffs: [],
      humanApprovalRequest: null,
      selectedAgentId: null,
      selectedTaskId: null,
    });

    _socket.emit("start_swarm", { feature_request: featureRequest });
  },

  handleEvent: (event: AgentEvent) => {
    const { agents } = get();
    const updatedAgents = new Map(agents);

    switch (event.event_type) {
      // ── Swarm lifecycle ──────────────────────────────────────────────
      case "swarm_started":
        set({ swarmStatus: "planning" });
        break;

      case "swarm_completed":
        set({ swarmStatus: "completed" });
        break;

      case "swarm_failed":
        set({ swarmStatus: "failed" });
        break;

      // ── Planning ─────────────────────────────────────────────────────
      case "planning_started":
        set({ swarmStatus: "planning" });
        _upsertAgent(updatedAgents, event.agent_id, {
          type: event.agent_type,
          status: "thinking",
          currentTaskId: null,
          thinkingStream: "",
        });
        break;

      case "planning_completed": {
        const dag = event.data.dag as TaskDAG | undefined;
        set({
          swarmStatus: "executing",
          dag: dag ?? get().dag,
        });
        _upsertAgent(updatedAgents, event.agent_id, { status: "done" });
        break;
      }

      // ── Task lifecycle ───────────────────────────────────────────────
      case "task_started":
        _upsertAgent(updatedAgents, event.agent_id, {
          type: event.agent_type,
          status: "thinking",
          currentTaskId: event.task_id,
          thinkingStream: "",
        });
        _updateSubTaskStatus(set, get, event.task_id, "running", event.agent_id);
        break;

      case "task_completed":
        _upsertAgent(updatedAgents, event.agent_id, {
          status: "done",
          currentTaskId: null,
        });
        _updateSubTaskStatus(set, get, event.task_id, "completed");
        break;

      case "task_failed":
        _upsertAgent(updatedAgents, event.agent_id, {
          status: "error",
          currentTaskId: null,
        });
        _updateSubTaskStatus(set, get, event.task_id, "failed");
        break;

      // ── Agent activity ───────────────────────────────────────────────
      case "agent_thinking": {
        const existing = updatedAgents.get(event.agent_id);
        const chunk = (event.data.chunk as string) ?? "";
        _upsertAgent(updatedAgents, event.agent_id, {
          type: event.agent_type,
          status: "thinking",
          // Keep only the tail so a long run can't grow memory without bound
          thinkingStream: trimThinking((existing?.thinkingStream ?? "") + chunk),
        });
        break;
      }

      case "agent_tool_call": {
        _upsertAgent(updatedAgents, event.agent_id, { status: "tool_calling" });
        const toolCall: ToolCallEvent = {
          id: (event.data.tool_call_id as string) ?? crypto.randomUUID(),
          agent_id: event.agent_id,
          tool_name: (event.data.tool_name as string) ?? "unknown",
          tool_input: (event.data.tool_input as Record<string, unknown>) ?? {},
          tool_output: null,
          timestamp: event.timestamp,
          status: "pending",
        };
        set((state) => ({ toolCalls: [...state.toolCalls, toolCall] }));
        break;
      }

      case "agent_tool_result": {
        _upsertAgent(updatedAgents, event.agent_id, { status: "thinking" });
        const toolId = event.data.tool_call_id as string;
        if (toolId) {
          set((state) => ({
            toolCalls: state.toolCalls.map((tc) =>
              tc.id === toolId
                ? {
                    ...tc,
                    tool_output:
                      (event.data.tool_output as Record<string, unknown>) ?? {},
                    status: "completed" as const,
                  }
                : tc
            ),
          }));
        }
        break;
      }

      // ── Code diffs ───────────────────────────────────────────────────
      case "code_diff_generated": {
        const diff: CodeDiff = {
          task_id: event.task_id ?? "",
          file_path: (event.data.file_path as string) ?? "",
          old_content: (event.data.old_content as string) ?? "",
          new_content: (event.data.new_content as string) ?? "",
          diff: (event.data.diff as string) ?? "",
          timestamp: event.timestamp,
        };
        set((state) => ({ codeDiffs: [...state.codeDiffs, diff] }));
        break;
      }

      // ── Review ───────────────────────────────────────────────────────
      case "review_requested":
        set({ swarmStatus: "reviewing" });
        _updateSubTaskStatus(set, get, event.task_id, "needs_review");
        break;

      // ── Human approval ───────────────────────────────────────────────
      case "human_approval_needed": {
        const request: ApprovalRequest = {
          id: crypto.randomUUID(),
          task_id: event.task_id ?? "",
          agent_id: event.agent_id,
          message: event.message,
          details: event.data,
          timestamp: event.timestamp,
        };
        set({ humanApprovalRequest: request });
        break;
      }

      case "human_approval_received":
        set({ humanApprovalRequest: null });
        break;

      // ── Integration ──────────────────────────────────────────────────
      case "integration_started":
      case "integration_completed":
        break;

      // ── Replanning ───────────────────────────────────────────────────
      case "replan_triggered":
        set({ swarmStatus: "planning" });
        break;

      default:
        break;
    }

    // Auto-select the first active agent if none is selected
    const currentSelected = get().selectedAgentId;
    let autoSelect: string | null = null;
    if (!currentSelected) {
      // Pick the first agent that is thinking or tool_calling
      for (const [id, ag] of updatedAgents) {
        if (ag.status === "thinking" || ag.status === "tool_calling") {
          autoSelect = id;
          break;
        }
      }
    }

    // Always append event and update agents map
    set((state) => ({
      events: [...state.events, event],
      agents: updatedAgents,
      ...(autoSelect ? { selectedAgentId: autoSelect } : {}),
    }));
  },

  approveHumanRequest: (approved: boolean, feedback?: string) => {
    const { _socket, humanApprovalRequest } = get();
    if (!_socket || !humanApprovalRequest) return;

    _socket.emit("human_approval", {
      request_id: humanApprovalRequest.id,
      approved,
      feedback: feedback ?? "",
    });

    set({ humanApprovalRequest: null });
  },

  reset: () => {
    const { _socket } = get();
    set({ ...initialState, _socket });
  },
}));

// ── Helper: upsert an agent in the map ─────────────────────────────────────

function _upsertAgent(
  agents: Map<string, AgentState>,
  agentId: string,
  partial: Partial<Omit<AgentState, "id">>
) {
  const existing = agents.get(agentId);
  agents.set(agentId, {
    id: agentId,
    type: partial.type ?? existing?.type ?? "unknown",
    status: partial.status ?? existing?.status ?? "idle",
    currentTaskId:
      partial.currentTaskId !== undefined
        ? partial.currentTaskId
        : existing?.currentTaskId ?? null,
    thinkingStream:
      partial.thinkingStream !== undefined
        ? partial.thinkingStream
        : existing?.thinkingStream ?? "",
  });
}

// ── Helper: update a subtask status inside the DAG ─────────────────────────

function _updateSubTaskStatus(
  set: (fn: (state: SwarmStore) => Partial<SwarmStore>) => void,
  get: () => SwarmStore,
  taskId: string | null,
  status: string,
  assignedAgentId?: string
) {
  if (!taskId) return;
  const dag = get().dag;
  if (!dag) return;

  set(() => ({
    dag: {
      ...dag,
      subtasks: dag.subtasks.map((st) =>
        st.id === taskId
          ? {
              ...st,
              status: status as any,
              ...(assignedAgentId ? { assigned_agent_id: assignedAgentId } : {}),
              ...(status === "running" ? { started_at: new Date().toISOString() } : {}),
              ...(status === "completed" || status === "failed"
                ? { completed_at: new Date().toISOString() }
                : {}),
            }
          : st
      ),
    },
  }));
}
