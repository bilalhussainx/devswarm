import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/api", () => ({ api: {} }));

const { useDaemonStore } = await import("@/stores/daemonStore");
import type { RepoEventItem } from "@/lib/types";

const item = (id: string) => ({ id }) as unknown as RepoEventItem;
const store = () => useDaemonStore.getState();

beforeEach(() => {
  useDaemonStore.setState({ events: [], pendingApprovals: [] });
});

describe("daemon store", () => {
  it("adds newest events first and keeps at most 100", () => {
    for (let i = 0; i < 105; i++) store().addEvent(item(`e${i}`));
    expect(store().events).toHaveLength(100);
    expect(store().events[0]!.id).toBe("e104");
  });

  it("adds and removes pending approvals", () => {
    store().addPendingApproval(item("a"));
    store().addPendingApproval(item("b"));
    store().removePendingApproval("a");
    expect(store().pendingApprovals.map((e) => e.id)).toEqual(["b"]);
  });
});
