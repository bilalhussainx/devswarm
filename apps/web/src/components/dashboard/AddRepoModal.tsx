"use client";

import { useEffect, useState } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import { api } from "@/lib/api";

interface GitHubRepo {
  id: number;
  full_name: string;
  name: string;
  owner: { login: string };
  default_branch: string;
  private: boolean;
  description: string | null;
  language: string | null;
}

interface AddRepoModalProps {
  open: boolean;
  onClose: () => void;
  onAdded: () => void;
}

export default function AddRepoModal({
  open,
  onClose,
  onAdded,
}: AddRepoModalProps) {
  const [ghRepos, setGhRepos] = useState<GitHubRepo[]>([]);
  const [loading, setLoading] = useState(false);
  const [connecting, setConnecting] = useState<string | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open) return;
    setLoading(true);
    setError("");

    fetch("/api/github/repos")
      .then((r) => {
        if (!r.ok) throw new Error("Failed to fetch repositories");
        return r.json();
      })
      .then(setGhRepos)
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [open]);

  const connect = async (ghRepo: GitHubRepo) => {
    setConnecting(ghRepo.full_name);
    try {
      await api.repos.create({
        owner: ghRepo.owner.login,
        name: ghRepo.name,
        full_name: ghRepo.full_name,
        default_branch: ghRepo.default_branch,
        is_private: ghRepo.private,
        description: ghRepo.description,
        language: ghRepo.language,
      });
      onAdded();
      onClose();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setConnecting(null);
    }
  };

  return (
    <Dialog.Root open={open} onOpenChange={(v) => !v && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 bg-black/60 z-40" />
        <Dialog.Content className="fixed left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 z-50 w-full max-w-lg max-h-[70vh] rounded-lg border border-border bg-card p-6 overflow-hidden flex flex-col">
          <Dialog.Title className="text-lg font-bold mb-1">
            Add Repository
          </Dialog.Title>
          <Dialog.Description className="text-sm text-muted-foreground mb-4">
            Select a GitHub repository to connect to DevSwarm.
          </Dialog.Description>

          {error && (
            <div className="mb-3 p-2 text-xs text-red-400 bg-red-500/10 rounded">
              {error}
            </div>
          )}

          <div className="flex-1 overflow-y-auto space-y-2">
            {loading && (
              <p className="text-sm text-muted-foreground animate-pulse">
                Loading your GitHub repositories...
              </p>
            )}
            {!loading &&
              ghRepos.map((repo) => (
                <div
                  key={repo.id}
                  className="flex items-center justify-between p-3 rounded border border-border hover:border-indigo-500/30 transition-colors"
                >
                  <div>
                    <p className="text-sm font-medium">{repo.full_name}</p>
                    <p className="text-xs text-muted-foreground">
                      {repo.language || "Unknown"} &middot;{" "}
                      {repo.private ? "Private" : "Public"}
                    </p>
                  </div>
                  <button
                    onClick={() => connect(repo)}
                    disabled={connecting === repo.full_name}
                    className="px-3 py-1.5 text-xs font-medium rounded bg-indigo-600 text-white hover:bg-indigo-500 disabled:opacity-50 transition-colors"
                  >
                    {connecting === repo.full_name ? "Connecting..." : "Connect"}
                  </button>
                </div>
              ))}
          </div>

          <div className="mt-4 flex justify-end">
            <Dialog.Close className="px-4 py-2 text-xs text-muted-foreground hover:text-foreground transition-colors">
              Cancel
            </Dialog.Close>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
