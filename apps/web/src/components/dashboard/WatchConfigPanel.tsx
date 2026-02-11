"use client";

import { useEffect, useState, useCallback } from "react";
import { api, Repository } from "@/lib/api";
import type { WatchConfig } from "@/lib/types";

interface Props {
  repoId: string;
}

export default function WatchConfigPanel({ repoId }: Props) {
  const [repo, setRepo] = useState<Repository | null>(null);
  const [config, setConfig] = useState<WatchConfig>({
    watch_ci: false,
    watch_issues: false,
    watch_prs: false,
    trigger_labels: null,
    auto_approve: false,
    max_fixes_per_day: 5,
    polling_interval_seconds: 300,
  });
  const [labelInput, setLabelInput] = useState("");
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    async function load() {
      try {
        const r = await api.repos.get(repoId);
        setRepo(r);
        setConfig({
          watch_ci: r.watch_ci,
          watch_issues: r.watch_issues,
          watch_prs: r.watch_prs,
          trigger_labels: r.trigger_labels,
          auto_approve: r.auto_approve,
          max_fixes_per_day: r.max_fixes_per_day,
          polling_interval_seconds: r.polling_interval_seconds,
        });
      } catch {
        setError("Failed to load repository config");
      }
    }
    load();
  }, [repoId]);

  const handleSave = useCallback(async () => {
    setSaving(true);
    setSaved(false);
    setError(null);
    try {
      await api.repos.updateConfig(repoId, config);
      setSaved(true);
      setTimeout(() => setSaved(false), 2000);
    } catch {
      setError("Failed to save config");
    } finally {
      setSaving(false);
    }
  }, [repoId, config]);

  const addLabel = useCallback(() => {
    const label = labelInput.trim();
    if (!label) return;
    const current = config.trigger_labels ?? [];
    if (!current.includes(label)) {
      setConfig((c) => ({ ...c, trigger_labels: [...current, label] }));
    }
    setLabelInput("");
  }, [labelInput, config.trigger_labels]);

  const removeLabel = useCallback(
    (label: string) => {
      const current = config.trigger_labels ?? [];
      const next = current.filter((l) => l !== label);
      setConfig((c) => ({
        ...c,
        trigger_labels: next.length > 0 ? next : null,
      }));
    },
    [config.trigger_labels]
  );

  if (!repo) {
    return (
      <div className="p-6 text-sm text-muted-foreground">
        {error ?? "Loading config..."}
      </div>
    );
  }

  return (
    <div className="p-6 max-w-2xl space-y-6">
      <div>
        <h3 className="text-sm font-semibold mb-1">Watch Configuration</h3>
        <p className="text-xs text-muted-foreground">
          Configure what the daemon monitors for{" "}
          <span className="font-medium text-foreground">{repo.full_name}</span>.
        </p>
      </div>

      {/* Watch toggles */}
      <div className="space-y-3">
        <h4 className="text-xs font-medium text-muted-foreground uppercase tracking-wide">
          Event Sources
        </h4>
        <Toggle
          label="Watch CI Failures"
          description="Monitor GitHub Actions for failed workflow runs"
          checked={config.watch_ci}
          onChange={(v) => setConfig((c) => ({ ...c, watch_ci: v }))}
        />
        <Toggle
          label="Watch Issues"
          description="Monitor new issues with matching trigger labels"
          checked={config.watch_issues}
          onChange={(v) => setConfig((c) => ({ ...c, watch_issues: v }))}
        />
        <Toggle
          label="Watch Pull Requests"
          description="Monitor PRs with failing checks or stale reviews"
          checked={config.watch_prs}
          onChange={(v) => setConfig((c) => ({ ...c, watch_prs: v }))}
        />
      </div>

      {/* Trigger labels */}
      <div className="space-y-2">
        <h4 className="text-xs font-medium text-muted-foreground uppercase tracking-wide">
          Trigger Labels
        </h4>
        <p className="text-xs text-muted-foreground">
          Only issues with these labels will be picked up.
        </p>
        <div className="flex flex-wrap gap-1.5 min-h-[28px]">
          {(config.trigger_labels ?? []).map((label) => (
            <span
              key={label}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs bg-indigo-500/15 text-indigo-300 border border-indigo-500/20"
            >
              {label}
              <button
                onClick={() => removeLabel(label)}
                className="text-indigo-400 hover:text-white ml-0.5"
              >
                x
              </button>
            </span>
          ))}
        </div>
        <div className="flex gap-2">
          <input
            type="text"
            value={labelInput}
            onChange={(e) => setLabelInput(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && addLabel()}
            placeholder="e.g. devswarm, auto-fix"
            className="flex-1 px-3 py-1.5 text-xs rounded-md border border-border bg-background text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-indigo-500"
          />
          <button
            onClick={addLabel}
            className="px-3 py-1.5 text-xs rounded-md border border-border bg-card text-muted-foreground hover:bg-muted"
          >
            Add
          </button>
        </div>
      </div>

      {/* Auto-approve */}
      <div className="space-y-3">
        <h4 className="text-xs font-medium text-muted-foreground uppercase tracking-wide">
          Automation
        </h4>
        <Toggle
          label="Auto-approve Fixes"
          description="Automatically dispatch triaged events to the swarm without human approval"
          checked={config.auto_approve}
          onChange={(v) => setConfig((c) => ({ ...c, auto_approve: v }))}
          warning={
            config.auto_approve
              ? "The AI agent will create PRs without manual review."
              : undefined
          }
        />
      </div>

      {/* Numeric settings */}
      <div className="grid grid-cols-2 gap-4">
        <NumberInput
          label="Max Fixes / Day"
          value={config.max_fixes_per_day}
          onChange={(v) => setConfig((c) => ({ ...c, max_fixes_per_day: v }))}
          min={1}
          max={50}
        />
        <NumberInput
          label="Poll Interval (seconds)"
          value={config.polling_interval_seconds}
          onChange={(v) =>
            setConfig((c) => ({ ...c, polling_interval_seconds: v }))
          }
          min={60}
          max={3600}
        />
      </div>

      {/* Save */}
      <div className="flex items-center gap-3 pt-2">
        <button
          onClick={handleSave}
          disabled={saving}
          className="px-4 py-2 text-xs font-medium rounded-md bg-indigo-600 text-white hover:bg-indigo-500 disabled:opacity-50 transition-colors"
        >
          {saving ? "Saving..." : "Save Configuration"}
        </button>
        {saved && (
          <span className="text-xs text-emerald-400">Saved successfully</span>
        )}
        {error && <span className="text-xs text-red-400">{error}</span>}
      </div>
    </div>
  );
}

/* ── Sub-components ────────────────────────────────────────────────────────── */

function Toggle({
  label,
  description,
  checked,
  onChange,
  warning,
}: {
  label: string;
  description: string;
  checked: boolean;
  onChange: (v: boolean) => void;
  warning?: string;
}) {
  return (
    <label className="flex items-start gap-3 cursor-pointer group">
      <button
        role="switch"
        aria-checked={checked}
        onClick={() => onChange(!checked)}
        className={`relative mt-0.5 h-5 w-9 rounded-full shrink-0 transition-colors ${
          checked ? "bg-indigo-600" : "bg-zinc-700"
        }`}
      >
        <span
          className={`absolute top-0.5 left-0.5 h-4 w-4 rounded-full bg-white transition-transform ${
            checked ? "translate-x-4" : ""
          }`}
        />
      </button>
      <div>
        <span className="text-sm font-medium">{label}</span>
        <p className="text-xs text-muted-foreground">{description}</p>
        {warning && (
          <p className="text-xs text-amber-400 mt-0.5">{warning}</p>
        )}
      </div>
    </label>
  );
}

function NumberInput({
  label,
  value,
  onChange,
  min,
  max,
}: {
  label: string;
  value: number;
  onChange: (v: number) => void;
  min: number;
  max: number;
}) {
  return (
    <div className="space-y-1">
      <label className="text-xs font-medium text-muted-foreground">
        {label}
      </label>
      <input
        type="number"
        value={value}
        onChange={(e) => {
          const n = parseInt(e.target.value, 10);
          if (!isNaN(n) && n >= min && n <= max) onChange(n);
        }}
        min={min}
        max={max}
        className="w-full px-3 py-1.5 text-sm rounded-md border border-border bg-background text-foreground focus:outline-none focus:ring-1 focus:ring-indigo-500"
      />
    </div>
  );
}
