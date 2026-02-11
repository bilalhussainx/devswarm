"""GitHub API server — mirrors the FilesystemServer / GitServer interface
but operates on remote GitHub repositories via the REST API.

Uses httpx for async HTTP and includes a simple TTL cache to stay within
GitHub's rate limits (5000 req/hr for authenticated users).
"""

from __future__ import annotations

import asyncio
import base64
import fnmatch
import hashlib
import re
import time
from typing import Any

import httpx

# Cache entries older than this are evicted
_CACHE_TTL = 300  # 5 minutes


class GitHubAPIServer:
    """Async GitHub REST API client that exposes the same interface as
    FilesystemServer and GitServer so agents can use identical tool names.
    """

    def __init__(
        self,
        token: str,
        owner: str,
        repo: str,
        branch: str = "main",
    ) -> None:
        self.owner = owner
        self.repo = repo
        self.branch = branch
        self._headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        self._base = f"https://api.github.com/repos/{owner}/{repo}"
        self._client: httpx.AsyncClient | None = None
        self._cache: dict[str, tuple[float, Any]] = {}

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                headers=self._headers,
                timeout=30.0,
            )
        return self._client

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    # ── Caching helpers ───────────────────────────────────────────────────

    def _cache_get(self, key: str) -> Any | None:
        entry = self._cache.get(key)
        if entry and (time.time() - entry[0]) < _CACHE_TTL:
            return entry[1]
        if entry:
            del self._cache[key]
        return None

    def _cache_set(self, key: str, value: Any) -> None:
        self._cache[key] = (time.time(), value)

    # ── API helpers ───────────────────────────────────────────────────────

    async def _get(self, path: str, params: dict | None = None) -> Any:
        client = await self._get_client()
        resp = await client.get(f"{self._base}{path}", params=params)
        resp.raise_for_status()
        return resp.json()

    async def _put(self, path: str, json_body: dict) -> Any:
        client = await self._get_client()
        resp = await client.put(f"{self._base}{path}", json=json_body)
        resp.raise_for_status()
        return resp.json()

    async def _post(self, path: str, json_body: dict) -> Any:
        client = await self._get_client()
        resp = await client.post(f"{self._base}{path}", json=json_body)
        resp.raise_for_status()
        return resp.json()

    # ── Filesystem-equivalent methods ─────────────────────────────────────

    async def read_file(self, path: str) -> str:
        """Read a file's content from the repository."""
        cache_key = f"file:{self.branch}:{path}"
        cached = self._cache_get(cache_key)
        if cached is not None:
            return cached

        data = await self._get(f"/contents/{path}", {"ref": self.branch})
        if data.get("encoding") == "base64":
            content = base64.b64decode(data["content"]).decode("utf-8")
        else:
            content = data.get("content", "")

        self._cache_set(cache_key, content)
        return content

    async def write_file(self, path: str, content: str) -> dict:
        """Create or update a file in the repository."""
        encoded = base64.b64encode(content.encode("utf-8")).decode("ascii")

        # Try to get existing file SHA (needed for updates)
        sha = None
        try:
            existing = await self._get(f"/contents/{path}", {"ref": self.branch})
            sha = existing.get("sha")
        except httpx.HTTPStatusError as e:
            if e.response.status_code != 404:
                raise

        body: dict[str, Any] = {
            "message": f"Update {path}",
            "content": encoded,
            "branch": self.branch,
        }
        if sha:
            body["sha"] = sha

        result = await self._put(f"/contents/{path}", body)

        # Invalidate cache
        self._cache.pop(f"file:{self.branch}:{path}", None)

        return {
            "path": path,
            "bytes_written": len(content.encode("utf-8")),
            "diff": "(GitHub API commit)",
            "commit_sha": result.get("commit", {}).get("sha", ""),
        }

    async def list_directory(
        self, path: str = ".", recursive: bool = False
    ) -> list[dict]:
        """List directory contents from the repository tree."""
        if recursive:
            return await self._list_tree_recursive()

        # Non-recursive: use contents API
        api_path = "" if path in (".", "/", "") else path
        try:
            data = await self._get(f"/contents/{api_path}", {"ref": self.branch})
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 404:
                return []
            raise

        if not isinstance(data, list):
            # Single file, not a directory
            return [
                {
                    "name": data.get("name", path),
                    "type": "file",
                    "size": data.get("size", 0),
                }
            ]

        entries = []
        for item in data:
            entries.append(
                {
                    "name": item["name"],
                    "type": "directory" if item["type"] == "dir" else "file",
                    "size": item.get("size", 0),
                }
            )
        return sorted(entries, key=lambda e: (e["type"] != "directory", e["name"]))

    async def _list_tree_recursive(self) -> list[dict]:
        """List all files using the Git Trees API (efficient for full listing)."""
        cache_key = f"tree:{self.branch}"
        cached = self._cache_get(cache_key)
        if cached is not None:
            return cached

        data = await self._get(
            f"/git/trees/{self.branch}", {"recursive": "1"}
        )
        entries = []
        for item in data.get("tree", []):
            if item["type"] == "blob":
                entries.append(
                    {
                        "name": item["path"],
                        "type": "file",
                        "size": item.get("size", 0),
                    }
                )
            elif item["type"] == "tree":
                entries.append(
                    {"name": item["path"], "type": "directory", "size": 0}
                )

        self._cache_set(cache_key, entries)
        return entries

    async def search_files(self, pattern: str, path: str = ".") -> list[dict]:
        """Search for a regex pattern in repository files.

        Falls back to fetching files and searching locally because the
        GitHub Code Search API has strict rate limits (30/min).
        """
        # Get all files
        tree = await self._list_tree_recursive()
        files = [
            e["name"]
            for e in tree
            if e["type"] == "file" and not _should_skip(e["name"])
        ]

        # If path is specified, filter to that directory
        if path and path not in (".", "/"):
            files = [f for f in files if f.startswith(path.rstrip("/") + "/")]

        compiled = re.compile(pattern, re.IGNORECASE)
        results: list[dict] = []

        # Search files in batches to avoid rate limiting
        batch_size = 10
        for i in range(0, min(len(files), 100), batch_size):
            batch = files[i : i + batch_size]
            tasks = [self.read_file(f) for f in batch]
            contents = await asyncio.gather(*tasks, return_exceptions=True)

            for file_path, content in zip(batch, contents):
                if isinstance(content, Exception):
                    continue
                for line_num, line in enumerate(content.split("\n"), 1):
                    if compiled.search(line):
                        results.append(
                            {
                                "file": file_path,
                                "line_number": line_num,
                                "line_content": line.strip()[:200],
                            }
                        )
                        if len(results) >= 50:
                            return results

        return results

    async def read_file_range(
        self, path: str, start_line: int, end_line: int
    ) -> str:
        """Read specific lines from a file (1-indexed, inclusive)."""
        content = await self.read_file(path)
        lines = content.split("\n")
        selected = lines[start_line - 1 : end_line]
        return "\n".join(selected)

    # ── Git-equivalent methods ────────────────────────────────────────────

    async def git_status(self) -> dict:
        """Compare the working branch to the default branch."""
        try:
            compare = await self._get(
                f"/compare/{self.branch}...{self.branch}"
            )
            files = compare.get("files", [])
            return {
                "branch": self.branch,
                "staged_files": [],
                "modified_files": [f["filename"] for f in files],
                "untracked_files": [],
            }
        except Exception:
            return {
                "branch": self.branch,
                "staged_files": [],
                "modified_files": [],
                "untracked_files": [],
            }

    async def git_create_branch(self, branch_name: str) -> dict:
        """Create a new branch from the current branch HEAD."""
        # Get the SHA of the current branch
        ref_data = await self._get(f"/git/ref/heads/{self.branch}")
        sha = ref_data["object"]["sha"]

        # Create the new branch
        await self._post(
            "/git/refs",
            {"ref": f"refs/heads/{branch_name}", "sha": sha},
        )

        # Switch to the new branch for subsequent operations
        old_branch = self.branch
        self.branch = branch_name

        return {
            "branch_name": branch_name,
            "base_branch": old_branch,
            "base_commit": sha,
        }

    async def git_commit(self, message: str, files: list[dict] | None = None) -> dict:
        """Commit files via the GitHub Contents API.

        If `files` is provided, each entry should have {path, content}.
        Otherwise this is a no-op (files are committed individually via write_file).
        """
        if not files:
            return {
                "commit_hash": "",
                "message": message,
                "files_changed": [],
                "error": "No files provided. Use write_file to commit individual files.",
            }

        committed_files = []
        last_sha = ""

        for f in files:
            result = await self.write_file(f["path"], f["content"])
            committed_files.append(f["path"])
            last_sha = result.get("commit_sha", "")

        return {
            "commit_hash": last_sha,
            "message": message,
            "files_changed": committed_files,
        }

    async def create_pull_request(
        self,
        title: str,
        body: str,
        head: str | None = None,
        base: str = "main",
    ) -> dict:
        """Create a pull request."""
        result = await self._post(
            "/pulls",
            {
                "title": title,
                "body": body,
                "head": head or self.branch,
                "base": base,
            },
        )
        return {
            "number": result["number"],
            "url": result["html_url"],
            "title": result["title"],
        }

    async def git_diff(self, file_path: str | None = None) -> str:
        """Get diff of changes (not directly supported on GitHub — returns empty)."""
        return "(Diff not available for GitHub mode — changes are committed directly)"

    async def git_stage(self, files: list[str]) -> dict:
        """No-op for GitHub mode — files are committed directly via write_file."""
        return {"staged_files": files}

    async def git_log(self, n: int = 10) -> list[dict]:
        """Get recent commit history."""
        data = await self._get(
            f"/commits", {"sha": self.branch, "per_page": n}
        )
        commits = []
        for c in data:
            commits.append(
                {
                    "hash": c["sha"][:8],
                    "message": c["commit"]["message"].split("\n")[0],
                    "author": c["commit"]["author"]["name"],
                    "date": c["commit"]["author"]["date"],
                }
            )
        return commits


def _should_skip(path: str) -> bool:
    """Skip binary / generated files during search."""
    skip_patterns = [
        "node_modules/*",
        ".git/*",
        "__pycache__/*",
        "*.pyc",
        "*.png",
        "*.jpg",
        "*.jpeg",
        "*.gif",
        "*.ico",
        "*.woff*",
        "*.ttf",
        "*.eot",
        "*.svg",
        "*.lock",
        "package-lock.json",
        "yarn.lock",
        "pnpm-lock.yaml",
    ]
    return any(fnmatch.fnmatch(path, p) for p in skip_patterns)
