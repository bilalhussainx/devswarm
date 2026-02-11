"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import type { Repository } from "@/lib/api";
import { api } from "@/lib/api";

export default function RepoList() {
  const [repos, setRepos] = useState<Repository[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.repos
      .list()
      .then(setRepos)
      .catch(() => {}) // Silently fail — user may not be authed for API yet
      .finally(() => setLoading(false));
  }, []);

  if (loading) {
    return (
      <div className="text-sm text-muted-foreground animate-pulse">
        Loading repositories...
      </div>
    );
  }

  if (repos.length === 0) return null;

  return (
    <>
      {repos.map((repo) => (
        <Link
          key={repo.id}
          href={`/workspace/${repo.id}`}
          className="group p-5 rounded-lg border border-border bg-card hover:border-indigo-500/50 hover:glow-indigo transition-all"
        >
          <div className="flex items-center gap-3 mb-3">
            <div className="h-8 w-8 rounded-full bg-emerald-500/20 flex items-center justify-center text-emerald-400 text-sm font-bold">
              {repo.name.charAt(0).toUpperCase()}
            </div>
            <div>
              <h3 className="font-semibold text-sm group-hover:text-indigo-300 transition-colors">
                {repo.full_name}
              </h3>
              <p className="text-xs text-muted-foreground">
                {repo.default_branch}
                {repo.is_private && " \u00B7 private"}
              </p>
            </div>
          </div>
          {repo.description && (
            <p className="text-xs text-muted-foreground line-clamp-2">
              {repo.description}
            </p>
          )}
          {repo.language && (
            <span className="inline-block mt-2 text-[10px] px-1.5 py-0.5 rounded bg-secondary text-muted-foreground">
              {repo.language}
            </span>
          )}
        </Link>
      ))}
    </>
  );
}
