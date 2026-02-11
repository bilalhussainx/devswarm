"use client";

import { useSession } from "next-auth/react";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import Link from "next/link";

export default function LandingPage() {
  const { data: session, status } = useSession();
  const router = useRouter();

  useEffect(() => {
    if (status === "authenticated") {
      router.replace("/dashboard");
    }
  }, [status, router]);

  return (
    <div className="flex flex-col items-center justify-center min-h-screen bg-dashboard-gradient px-6">
      <div className="max-w-2xl text-center">
        <h1 className="text-5xl font-bold tracking-tight mb-4">
          Dev<span className="text-indigo-400">Swarm</span>
        </h1>
        <p className="text-lg text-muted-foreground mb-8 leading-relaxed">
          Orchestrate parallel AI coding agents on your GitHub repositories.
          Plan, code, review, and test — all in one mission control dashboard.
        </p>

        <div className="flex items-center justify-center gap-4">
          <Link
            href="/auth/signin"
            className="px-6 py-3 rounded-md bg-indigo-600 text-white font-medium hover:bg-indigo-500 transition-colors"
          >
            Get Started
          </Link>
          <Link
            href="/workspace/local"
            className="px-6 py-3 rounded-md border border-border text-foreground font-medium hover:bg-card transition-colors"
          >
            Try Demo
          </Link>
        </div>

        <div className="mt-16 grid grid-cols-3 gap-8 text-left">
          <div>
            <h3 className="text-sm font-semibold mb-2 text-indigo-300">
              Parallel Agents
            </h3>
            <p className="text-xs text-muted-foreground leading-relaxed">
              Planner, Coder, Reviewer, and Tester agents work in parallel on
              your codebase using a DAG-based execution plan.
            </p>
          </div>
          <div>
            <h3 className="text-sm font-semibold mb-2 text-indigo-300">
              GitHub Integration
            </h3>
            <p className="text-xs text-muted-foreground leading-relaxed">
              Connect your repositories, and agents read, write, and create PRs
              directly via the GitHub API.
            </p>
          </div>
          <div>
            <h3 className="text-sm font-semibold mb-2 text-indigo-300">
              Real-Time Dashboard
            </h3>
            <p className="text-xs text-muted-foreground leading-relaxed">
              Watch agent reasoning, tool calls, and code diffs stream live.
              Approve or reject changes with human-in-the-loop control.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
