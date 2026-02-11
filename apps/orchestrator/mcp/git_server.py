from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from git import InvalidGitRepositoryError, Repo
from git.exc import GitCommandError


class GitServer:
    """Git operations on the target repository using GitPython."""

    def __init__(self, repo_path: str) -> None:
        self._root = Path(repo_path).resolve()
        self._repo: Repo | None = None

    def _get_repo(self) -> Repo:
        """Lazily open or init the git repo."""
        if self._repo is not None:
            return self._repo
        try:
            self._repo = Repo(self._root)
        except InvalidGitRepositoryError:
            # Initialize a new repo if one doesn't exist
            self._repo = Repo.init(self._root)
        return self._repo

    # ── 1. git_status ───────────────────────────────────────────────────

    async def git_status(self) -> dict:
        """Return current branch, modified, untracked, and staged files."""
        repo = self._get_repo()

        try:
            branch = repo.active_branch.name
        except TypeError:
            branch = "HEAD (detached)"

        # Staged (index vs HEAD)
        staged: list[str] = []
        try:
            diffs_staged = repo.index.diff("HEAD")
            staged = [d.a_path for d in diffs_staged]
        except Exception:
            # Empty repo with no commits yet
            staged = [item[0] for item in repo.index.entries]

        # Modified (working tree vs index)
        modified = [d.a_path for d in repo.index.diff(None)]

        # Untracked
        untracked = repo.untracked_files

        return {
            "branch": branch,
            "modified_files": modified,
            "untracked_files": untracked,
            "staged_files": staged,
        }

    # ── 2. git_diff ─────────────────────────────────────────────────────

    async def git_diff(self, file_path: str | None = None) -> str:
        """Return unified diff of unstaged changes.

        If file_path is provided, diff only that file.
        """
        repo = self._get_repo()
        try:
            if file_path:
                return repo.git.diff("--", file_path)
            return repo.git.diff()
        except GitCommandError as e:
            return f"Error getting diff: {e}"

    # ── 3. git_stage ────────────────────────────────────────────────────

    async def git_stage(self, files: list[str]) -> dict:
        """Stage files for commit.

        Returns {staged_files}.
        """
        repo = self._get_repo()
        repo.index.add(files)
        return {"staged_files": files}

    # ── 4. git_commit ───────────────────────────────────────────────────

    async def git_commit(self, message: str) -> dict:
        """Commit staged changes.

        Returns {commit_hash, message, files_changed}.
        """
        repo = self._get_repo()

        # Check there's something to commit
        staged = repo.index.diff("HEAD") if repo.head.is_valid() else list(repo.index.entries)
        if not staged:
            return {
                "commit_hash": None,
                "message": message,
                "files_changed": [],
                "error": "Nothing staged to commit",
            }

        commit = repo.index.commit(message)
        files_changed = list(commit.stats.files.keys())

        return {
            "commit_hash": commit.hexsha,
            "message": message,
            "files_changed": files_changed,
        }

    # ── 5. git_create_branch ────────────────────────────────────────────

    async def git_create_branch(self, branch_name: str) -> dict:
        """Create and checkout a new branch.

        Returns {branch_name, base_branch, base_commit}.
        """
        repo = self._get_repo()

        try:
            base_branch = repo.active_branch.name
        except TypeError:
            base_branch = "HEAD"

        base_commit = repo.head.commit.hexsha if repo.head.is_valid() else None

        # Create and checkout
        new_branch = repo.create_head(branch_name)
        new_branch.checkout()

        return {
            "branch_name": branch_name,
            "base_branch": base_branch,
            "base_commit": base_commit,
        }

    # ── 6. git_log ──────────────────────────────────────────────────────

    async def git_log(self, n: int = 10) -> list[dict]:
        """Return the last n commits.

        Returns [{hash, message, author, date}].
        """
        repo = self._get_repo()
        if not repo.head.is_valid():
            return []

        commits: list[dict] = []
        for commit in repo.iter_commits(max_count=n):
            commits.append(
                {
                    "hash": commit.hexsha[:8],
                    "message": commit.message.strip(),
                    "author": str(commit.author),
                    "date": datetime.fromtimestamp(
                        commit.committed_date, tz=timezone.utc
                    ).isoformat(),
                }
            )
        return commits
