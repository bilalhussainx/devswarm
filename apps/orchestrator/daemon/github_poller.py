"""GitHub Poller — fetches CI runs, issues, and PRs for a repository.

Uses httpx for async HTTP requests to the GitHub REST API.
Returns normalized event dicts ready for RepoEvent creation.
"""

from __future__ import annotations

from datetime import datetime, timezone, timedelta

import httpx


class GitHubPoller:
    """Polls GitHub API for events relevant to a watched repository."""

    def __init__(self, token: str, owner: str, repo: str) -> None:
        self.token = token
        self.owner = owner
        self.repo = repo
        self._headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        self._base = f"https://api.github.com/repos/{owner}/{repo}"

    async def get_failed_ci_runs(
        self, since: datetime | None = None
    ) -> list[dict]:
        """Get failed GitHub Actions workflow runs.

        Returns normalized event dicts with:
        source, event_type, title, external_id, external_url, payload
        """
        params: dict = {
            "status": "failure",
            "per_page": "10",
        }
        if since:
            params["created"] = f">={since.strftime('%Y-%m-%dT%H:%M:%SZ')}"

        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(
                f"{self._base}/actions/runs",
                headers=self._headers,
                params=params,
            )
            if resp.status_code != 200:
                return []

            data = resp.json()
            runs = data.get("workflow_runs", [])

        events = []
        for run in runs:
            # Skip runs older than 24 hours
            created_at = datetime.fromisoformat(
                run["created_at"].replace("Z", "+00:00")
            )
            if datetime.now(timezone.utc) - created_at > timedelta(hours=24):
                continue

            # Try to get a log excerpt from the run
            log_excerpt = await self._get_run_log_excerpt(run["id"])

            events.append({
                "source": "ci",
                "event_type": "ci_failure",
                "title": f"CI Failed: {run['name']} on {run.get('head_branch', 'unknown')}",
                "external_id": str(run["id"]),
                "external_url": run.get("html_url"),
                "payload": {
                    "run_id": run["id"],
                    "workflow_name": run.get("name", ""),
                    "branch": run.get("head_branch", ""),
                    "commit_sha": run.get("head_sha", ""),
                    "conclusion": run.get("conclusion", ""),
                    "log_excerpt": log_excerpt,
                },
            })

        return events

    async def _get_run_log_excerpt(self, run_id: int) -> str:
        """Try to get failed job annotations for a workflow run."""
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                # Get jobs for this run
                resp = await client.get(
                    f"{self._base}/actions/runs/{run_id}/jobs",
                    headers=self._headers,
                    params={"filter": "latest", "per_page": "5"},
                )
                if resp.status_code != 200:
                    return ""

                jobs = resp.json().get("jobs", [])
                failed_steps = []
                for job in jobs:
                    if job.get("conclusion") == "failure":
                        for step in job.get("steps", []):
                            if step.get("conclusion") == "failure":
                                failed_steps.append(
                                    f"Job: {job['name']} / Step: {step['name']}"
                                )

                if failed_steps:
                    return "Failed steps:\n" + "\n".join(failed_steps)
                return ""
        except Exception:
            return ""

    async def get_labeled_issues(
        self, labels: list[str], since: datetime | None = None
    ) -> list[dict]:
        """Get open issues with trigger labels.

        Returns normalized event dicts.
        """
        params: dict = {
            "labels": ",".join(labels),
            "state": "open",
            "per_page": "20",
            "sort": "created",
            "direction": "desc",
        }
        if since:
            params["since"] = since.strftime("%Y-%m-%dT%H:%M:%SZ")

        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(
                f"{self._base}/issues",
                headers=self._headers,
                params=params,
            )
            if resp.status_code != 200:
                return []

            issues = resp.json()

        events = []
        for issue in issues:
            # Skip pull requests (GitHub issues API includes PRs)
            if issue.get("pull_request"):
                continue

            events.append({
                "source": "issue",
                "event_type": "new_issue",
                "title": f"Issue #{issue['number']}: {issue['title']}",
                "external_id": str(issue["number"]),
                "external_url": issue.get("html_url"),
                "payload": {
                    "number": issue["number"],
                    "title": issue["title"],
                    "body": (issue.get("body") or "")[:3000],
                    "labels": [
                        lbl["name"] if isinstance(lbl, dict) else str(lbl)
                        for lbl in issue.get("labels", [])
                    ],
                    "user": issue.get("user", {}).get("login", ""),
                },
            })

        return events

    async def get_stale_prs(self, stale_days: int = 7) -> list[dict]:
        """Get PRs that have been open without updates for stale_days.

        Returns normalized event dicts.
        """
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(
                f"{self._base}/pulls",
                headers=self._headers,
                params={
                    "state": "open",
                    "sort": "updated",
                    "direction": "asc",
                    "per_page": "10",
                },
            )
            if resp.status_code != 200:
                return []

            prs = resp.json()

        cutoff = datetime.now(timezone.utc) - timedelta(days=stale_days)
        events = []

        for pr in prs:
            updated_at = datetime.fromisoformat(
                pr["updated_at"].replace("Z", "+00:00")
            )
            if updated_at > cutoff:
                continue  # Not stale yet

            events.append({
                "source": "pr",
                "event_type": "stale_pr",
                "title": f"Stale PR #{pr['number']}: {pr['title']}",
                "external_id": f"stale-{pr['number']}",
                "external_url": pr.get("html_url"),
                "payload": {
                    "number": pr["number"],
                    "title": pr["title"],
                    "body": (pr.get("body") or "")[:2000],
                    "user": pr.get("user", {}).get("login", ""),
                    "days_since_update": (
                        datetime.now(timezone.utc) - updated_at
                    ).days,
                },
            })

        return events

    async def get_failing_pr_checks(self) -> list[dict]:
        """Get PRs where the latest check suite has failed.

        Returns normalized event dicts.
        """
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(
                f"{self._base}/pulls",
                headers=self._headers,
                params={
                    "state": "open",
                    "per_page": "10",
                    "sort": "updated",
                    "direction": "desc",
                },
            )
            if resp.status_code != 200:
                return []

            prs = resp.json()

        events = []

        for pr in prs:
            # Check the combined status for the PR's head commit
            try:
                async with httpx.AsyncClient(timeout=15) as client:
                    status_resp = await client.get(
                        f"{self._base}/commits/{pr['head']['sha']}/status",
                        headers=self._headers,
                    )
                    if status_resp.status_code != 200:
                        continue

                    status_data = status_resp.json()
                    if status_data.get("state") != "failure":
                        continue

                    # Collect failed status contexts
                    failed_contexts = [
                        s.get("context", "unknown")
                        for s in status_data.get("statuses", [])
                        if s.get("state") == "failure"
                    ]

                events.append({
                    "source": "pr",
                    "event_type": "failing_pr_checks",
                    "title": f"Failing checks on PR #{pr['number']}: {pr['title']}",
                    "external_id": f"check-{pr['number']}-{pr['head']['sha'][:7]}",
                    "external_url": pr.get("html_url"),
                    "payload": {
                        "number": pr["number"],
                        "title": pr["title"],
                        "head_sha": pr["head"]["sha"],
                        "failed_checks": failed_contexts,
                    },
                })
            except Exception:
                continue

        return events
