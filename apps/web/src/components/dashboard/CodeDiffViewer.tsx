"use client";

import { useMemo, useState } from "react";
import ReactDiffViewer, { DiffMethod } from "react-diff-viewer-continued";
import { cn } from "@/lib/utils";
import { useSwarmStore } from "@/stores/swarmStore";

const diffStyles = {
  variables: {
    dark: {
      diffViewerBackground: "#0a0a0f",
      diffViewerColor: "#e4e4e7",
      addedBackground: "#052e16",
      addedColor: "#86efac",
      removedBackground: "#450a0a",
      removedColor: "#fca5a5",
      wordAddedBackground: "#065f46",
      wordRemovedBackground: "#7f1d1d",
      addedGutterBackground: "#052e16",
      removedGutterBackground: "#450a0a",
      gutterBackground: "#0a0a0f",
      gutterBackgroundDark: "#09090b",
      highlightBackground: "#1e1b4b",
      highlightGutterBackground: "#1e1b4b",
      codeFoldGutterBackground: "#12121a",
      codeFoldBackground: "#12121a",
      emptyLineBackground: "#0a0a0f",
      gutterColor: "#52525b",
      addedGutterColor: "#4ade80",
      removedGutterColor: "#f87171",
      codeFoldContentColor: "#71717a",
      diffViewerTitleBackground: "#12121a",
      diffViewerTitleColor: "#a1a1aa",
      diffViewerTitleBorderColor: "#27272a",
    },
  },
};

export default function CodeDiffViewer() {
  const codeDiffs = useSwarmStore((s) => s.codeDiffs);
  const selectedTaskId = useSwarmStore((s) => s.selectedTaskId);
  const [activeTab, setActiveTab] = useState(0);

  // Filter diffs: show selected task's diffs, or all if none selected
  const filteredDiffs = useMemo(() => {
    if (selectedTaskId) {
      const taskDiffs = codeDiffs.filter((d) => d.task_id === selectedTaskId);
      return taskDiffs.length > 0 ? taskDiffs : codeDiffs;
    }
    return codeDiffs;
  }, [codeDiffs, selectedTaskId]);

  if (filteredDiffs.length === 0) {
    return (
      <div className="flex h-full items-center justify-center text-muted-foreground p-4">
        <p className="text-sm">Code diffs will appear as agents make changes</p>
      </div>
    );
  }

  const currentDiff = filteredDiffs[activeTab] || filteredDiffs[0];

  return (
    <div className="flex flex-col h-full">
      {/* File tabs */}
      {filteredDiffs.length > 1 && (
        <div className="flex gap-0 border-b border-border overflow-x-auto">
          {filteredDiffs.map((diff, i) => {
            const fileName = diff.file_path.split("/").pop() || diff.file_path;
            return (
              <button
                key={`${diff.file_path}-${i}`}
                onClick={() => setActiveTab(i)}
                className={cn(
                  "px-3 py-1.5 text-xs font-mono border-b-2 transition-colors whitespace-nowrap",
                  i === activeTab
                    ? "border-indigo-500 text-indigo-300 bg-indigo-500/5"
                    : "border-transparent text-muted-foreground hover:text-foreground"
                )}
              >
                {fileName}
              </button>
            );
          })}
        </div>
      )}

      {/* File path header */}
      <div className="px-3 py-1.5 text-xs font-mono text-muted-foreground bg-card border-b border-border">
        {currentDiff.file_path}
      </div>

      {/* Diff viewer */}
      <div className="flex-1 overflow-auto text-xs">
        <ReactDiffViewer
          oldValue={currentDiff.old_content}
          newValue={currentDiff.new_content}
          splitView={false}
          useDarkTheme
          styles={diffStyles}
          compareMethod={DiffMethod.WORDS}
        />
      </div>
    </div>
  );
}
