import { beforeEach, describe, expect, it, vi } from "vitest";
import { MAX_THINKING_CHARS, trimThinking, useSwarmStore } from "@/stores/swarmStore";
import type { AgentEvent, TaskDAG } from "@/lib/types";

function event(event_type: AgentEvent["event_type"], extra: Partial<AgentEvent> = {}): AgentEvent {
  return {
    event_type,
    agent_id: "coder-1",
    agent_type: "coder",
    task_id: null,
    timestamp: "2026-12-09T12:00:00Z",
    data: {},
    message: "",
    ...extra,
  };
}

const dag = {
  id: "dag_1",
  feature_request: "Make the header crimson",
  subtasks: [
    { id: "task_001", title: "Recolour header", status: "pending" },
    { id: "task_002", title: "Update footer", status: "pending" },
  ],
  edges: [],
  status: "planning",
} as unknown as TaskDAG;

const store = () => useSwarmStore.getState();

beforeEach(() => {
  useSwarmStore.setState({ _socket: null });
  store().reset();
});

describe("swarm lifecycle", () => {
  it("startSwarm resets state and emits start_swarm over the socket", () => {
    const socket = { emit: vi.fn() };
    store()._setSocket(socket);
    store().handleEvent(event("swarm_failed"));

    store().startSwarm("Make the header crimson");

    expect(socket.emit).toHaveBeenCalledWith("start_swarm", { feature_request: "Make the header crimson" });
    expect(store().swarmStatus).toBe("planning");
    expect(store().events).toEqual([]);
  });

  it("startSwarm does nothing without a socket", () => {
    store().startSwarm("x");
    expect(store().swarmStatus).toBe("idle");
  });

  it.each([
    ["swarm_started", "planning"],
    ["planning_started", "planning"],
    ["review_requested", "reviewing"],
    ["replan_triggered", "planning"],
    ["swarm_completed", "completed"],
    ["swarm_failed", "failed"],
  ] as const)("%s sets status to %s", (type, status) => {
    store().handleEvent(event(type));
    expect(store().swarmStatus).toBe(status);
  });

  it("planning_completed stores the DAG and moves to executing", () => {
    store().handleEvent(event("planning_completed", { data: { dag } }));
    expect(store().swarmStatus).toBe("executing");
    expect(store().dag?.subtasks).toHaveLength(2);
  });

  it("records every event in order", () => {
    store().handleEvent(event("swarm_started"));
    store().handleEvent(event("planning_started"));
    expect(store().events.map((e) => e.event_type)).toEqual(["swarm_started", "planning_started"]);
  });
});

describe("task status in the DAG", () => {
  beforeEach(() => {
    store().handleEvent(event("planning_completed", { data: { dag } }));
  });

  it("marks a task running with its agent, then completed", () => {
    store().handleEvent(event("task_started", { task_id: "task_001" }));
    let task = store().dag!.subtasks[0]!;
    expect(task.status).toBe("running");
    expect(task.assigned_agent_id).toBe("coder-1");
    expect(task.started_at).toBeTruthy();

    store().handleEvent(event("task_completed", { task_id: "task_001" }));
    task = store().dag!.subtasks[0]!;
    expect(task.status).toBe("completed");
    expect(task.completed_at).toBeTruthy();
    expect(store().dag!.subtasks[1]!.status).toBe("pending");
  });

  it("marks a failed task and the agent as errored", () => {
    store().handleEvent(event("task_failed", { task_id: "task_002" }));
    expect(store().dag!.subtasks[1]!.status).toBe("failed");
    expect(store().agents.get("coder-1")?.status).toBe("error");
  });
});

describe("agents", () => {
  it("appends thinking chunks per agent and auto-selects the active agent", () => {
    store().handleEvent(event("agent_thinking", { data: { chunk: "Reading " } }));
    store().handleEvent(event("agent_thinking", { data: { chunk: "files" } }));
    expect(store().agents.get("coder-1")?.thinkingStream).toBe("Reading files");
    expect(store().selectedAgentId).toBe("coder-1");
  });

  it("caps the thinking stream so long runs do not grow memory forever", () => {
    const line = "x".repeat(99) + "\n";
    store().handleEvent(event("agent_thinking", { data: { chunk: line.repeat(MAX_THINKING_CHARS / 100) } }));
    store().handleEvent(event("agent_thinking", { data: { chunk: "END" } }));
    const stream = store().agents.get("coder-1")!.thinkingStream;
    expect(stream.length).toBeLessThanOrEqual(MAX_THINKING_CHARS);
    expect(stream.length).toBeGreaterThan(MAX_THINKING_CHARS - 200);
    expect(stream.startsWith("x")).toBe(true);
    expect(stream.endsWith("END")).toBe(true);
  });

  it("never leaves an unmatched code fence when trimming", () => {
    // The cut lands inside a long json block whose opening fence is lost.
    const text = "```json\n" + '{"k": 1}\n'.repeat(3000) + "```\nThe plan is ready.\n```json\n{}\n```\n";
    const trimmed = trimThinking(text);
    expect((trimmed.match(/```/g) ?? []).length % 2).toBe(0);
    expect(trimmed.startsWith("The plan is ready.")).toBe(true);
  });

  it("does not override a manual agent selection", () => {
    store().setSelectedAgentId("reviewer-1");
    store().handleEvent(event("agent_thinking", { data: { chunk: "hi" } }));
    expect(store().selectedAgentId).toBe("reviewer-1");
  });
});

describe("tool calls and diffs", () => {
  it("tracks a tool call from pending to completed", () => {
    store().handleEvent(
      event("agent_tool_call", { data: { tool_call_id: "tc1", tool_name: "read_file", tool_input: { path: "a.css" } } }),
    );
    expect(store().toolCalls[0]).toMatchObject({ id: "tc1", tool_name: "read_file", status: "pending" });
    expect(store().agents.get("coder-1")?.status).toBe("tool_calling");

    store().handleEvent(event("agent_tool_result", { data: { tool_call_id: "tc1", tool_output: { ok: true } } }));
    expect(store().toolCalls[0]).toMatchObject({ status: "completed", tool_output: { ok: true } });
  });

  it("collects code diffs", () => {
    store().handleEvent(
      event("code_diff_generated", { task_id: "task_001", data: { file_path: "a.css", diff: "+color: crimson" } }),
    );
    expect(store().codeDiffs).toEqual([
      expect.objectContaining({ task_id: "task_001", file_path: "a.css", diff: "+color: crimson" }),
    ]);
  });
});

describe("human approval", () => {
  it("opens a request and sends the decision over the socket", () => {
    const socket = { emit: vi.fn() };
    store()._setSocket(socket);
    store().handleEvent(event("human_approval_needed", { task_id: "task_001", message: "Please check" }));
    const request = store().humanApprovalRequest!;
    expect(request.message).toBe("Please check");

    store().approveHumanRequest(true, "looks good");
    expect(socket.emit).toHaveBeenCalledWith("human_approval", {
      request_id: request.id,
      approved: true,
      feedback: "looks good",
    });
    expect(store().humanApprovalRequest).toBeNull();
  });

  it("clears the request when the server confirms it", () => {
    store().handleEvent(event("human_approval_needed"));
    store().handleEvent(event("human_approval_received"));
    expect(store().humanApprovalRequest).toBeNull();
  });
});

describe("reset", () => {
  it("clears swarm state but keeps the socket", () => {
    const socket = { emit: vi.fn() };
    store()._setSocket(socket);
    store().handleEvent(event("agent_thinking", { data: { chunk: "x" } }));
    store().reset();
    expect(store().agents.size).toBe(0);
    expect(store().events).toEqual([]);
    expect(store()._socket).toBe(socket);
  });
});
