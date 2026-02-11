"use client";

import { useEffect, useState } from "react";

interface ModelInfo {
  name: string;
  loaded: boolean;
}

/**
 * Shows availability badges for the Triage (7B) and Main coding models.
 * Checks Ollama's /api/tags endpoint to see which models are available.
 */
export default function ModelStatusBadge() {
  const [triageModel, setTriageModel] = useState<ModelInfo>({
    name: "7B Triage",
    loaded: false,
  });
  const [mainModel, setMainModel] = useState<ModelInfo>({
    name: "32B Coder",
    loaded: false,
  });
  const [checked, setChecked] = useState(false);

  useEffect(() => {
    async function checkModels() {
      try {
        const res = await fetch("http://localhost:11434/api/tags");
        if (!res.ok) return;
        const data = await res.json();
        const names: string[] =
          data.models?.map((m: { name: string }) => m.name) ?? [];

        setTriageModel({
          name: "7B Triage",
          loaded: names.some(
            (n) => n.includes("qwen2.5-coder") && n.includes("7b")
          ),
        });
        setMainModel({
          name: "32B Coder",
          loaded: names.some(
            (n) => n.includes("qwen2.5-coder") && n.includes("32b")
          ),
        });
        setChecked(true);
      } catch {
        setChecked(true);
      }
    }

    checkModels();
    const interval = setInterval(checkModels, 60000); // Check every 60s
    return () => clearInterval(interval);
  }, []);

  if (!checked) return null;

  return (
    <div className="flex items-center gap-1.5">
      <Badge name={triageModel.name} loaded={triageModel.loaded} />
      <Badge name={mainModel.name} loaded={mainModel.loaded} />
    </div>
  );
}

function Badge({ name, loaded }: { name: string; loaded: boolean }) {
  return (
    <span
      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-medium ${
        loaded
          ? "bg-emerald-500/10 text-emerald-400 border border-emerald-500/20"
          : "bg-zinc-800 text-zinc-500 border border-zinc-700"
      }`}
    >
      <span
        className={`h-1.5 w-1.5 rounded-full ${
          loaded ? "bg-emerald-400" : "bg-zinc-600"
        }`}
      />
      {name}
    </span>
  );
}
