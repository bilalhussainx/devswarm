"use client";

import { useState } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import { cn } from "@/lib/utils";
import { useSwarmStore } from "@/stores/swarmStore";

interface HumanApprovalModalProps {
  onApprove: (approved: boolean, feedback?: string) => void;
}

const SEVERITY_STYLES: Record<string, { badge: string; text: string }> = {
  error: { badge: "bg-red-500/20 text-red-400 border-red-500/30", text: "Error" },
  warning: { badge: "bg-amber-500/20 text-amber-400 border-amber-500/30", text: "Warning" },
  suggestion: { badge: "bg-blue-500/20 text-blue-400 border-blue-500/30", text: "Suggestion" },
};

export default function HumanApprovalModal({ onApprove }: HumanApprovalModalProps) {
  const request = useSwarmStore((s) => s.humanApprovalRequest);
  const [feedback, setFeedback] = useState("");

  if (!request) return null;

  const comments = (request.details?.comments as any[]) || [];
  const summary = (request.details?.summary as string) || request.message;

  return (
    <Dialog.Root open={!!request}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 bg-black/60 backdrop-blur-sm z-50" />
        <Dialog.Content className="fixed left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 z-50 w-full max-w-2xl max-h-[85vh] overflow-y-auto rounded-xl border border-border bg-card p-6 shadow-2xl">
          <Dialog.Title className="text-lg font-semibold text-foreground flex items-center gap-2">
            <span className="text-xl">{"\uD83D\uDD0D"}</span>
            Review Requires Your Input
          </Dialog.Title>

          <Dialog.Description className="mt-2 text-sm text-muted-foreground">
            The reviewer agent has flagged items that need your decision.
          </Dialog.Description>

          {/* Summary */}
          <div className="mt-4 rounded-lg border border-border bg-secondary/50 p-4">
            <p className="text-sm text-foreground">{summary}</p>
          </div>

          {/* Review comments */}
          {comments.length > 0 && (
            <div className="mt-4 space-y-3">
              <h3 className="text-sm font-medium text-muted-foreground">
                Comments ({comments.length})
              </h3>
              {comments.map((comment: any, i: number) => {
                const severity = SEVERITY_STYLES[comment.severity] || SEVERITY_STYLES.suggestion;
                return (
                  <div
                    key={i}
                    className="rounded-lg border border-border bg-background p-3"
                  >
                    <div className="flex items-center gap-2 mb-1.5">
                      <span
                        className={cn(
                          "text-xs px-1.5 py-0.5 rounded border font-medium",
                          severity.badge
                        )}
                      >
                        {severity.text}
                      </span>
                      {comment.file_path && (
                        <span className="text-xs font-mono text-muted-foreground">
                          {comment.file_path}
                          {comment.line ? `:${comment.line}` : ""}
                        </span>
                      )}
                    </div>
                    <p className="text-sm text-foreground">{comment.comment}</p>
                  </div>
                );
              })}
            </div>
          )}

          {/* Feedback field */}
          <div className="mt-4">
            <label className="text-sm text-muted-foreground">
              Additional instructions for the agents (optional)
            </label>
            <textarea
              value={feedback}
              onChange={(e) => setFeedback(e.target.value)}
              placeholder="e.g. Please also handle the edge case where..."
              className="mt-1.5 w-full rounded-lg border border-border bg-background p-3 text-sm text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-indigo-500 resize-none"
              rows={3}
            />
          </div>

          {/* Actions */}
          <div className="mt-6 flex justify-end gap-3">
            <button
              onClick={() => {
                setFeedback("");
                onApprove(false, feedback);
              }}
              className="px-4 py-2 rounded-lg border border-red-500/30 bg-red-500/10 text-red-400 text-sm font-medium hover:bg-red-500/20 transition-colors"
            >
              Reject &amp; Stop
            </button>
            <button
              onClick={() => {
                setFeedback("");
                onApprove(true, feedback);
              }}
              className="px-4 py-2 rounded-lg border border-emerald-500/30 bg-emerald-500/10 text-emerald-400 text-sm font-medium hover:bg-emerald-500/20 transition-colors"
            >
              Approve &amp; Continue
            </button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
