"""LangChain tool wrappers for Git operations."""

from __future__ import annotations

import json

from langchain_core.tools import tool

from config import settings
from mcp.git_server import GitServer

_server: GitServer | None = None


def _get_server() -> GitServer:
    global _server
    if _server is None:
        _server = GitServer(settings.TARGET_REPO_PATH)
    return _server


@tool
async def git_status() -> str:
    """Get the current git status of the project.

    Returns the current branch, modified files, untracked files, and staged files.
    Use this before committing to understand what has changed.
    """
    try:
        result = await _get_server().git_status()
        parts = [f"Branch: {result['branch']}"]
        if result["staged_files"]:
            parts.append(f"Staged: {', '.join(result['staged_files'])}")
        if result["modified_files"]:
            parts.append(f"Modified: {', '.join(result['modified_files'])}")
        if result["untracked_files"]:
            parts.append(f"Untracked: {', '.join(result['untracked_files'])}")
        if not any(
            result[k]
            for k in ("staged_files", "modified_files", "untracked_files")
        ):
            parts.append("Working tree clean")
        return "\n".join(parts)
    except Exception as e:
        return f"Error: {e}"


@tool
async def git_diff(file_path: str | None = None) -> str:
    """Get the unified diff of unstaged changes in the project.

    Shows exactly what lines were added, removed, or modified.

    Args:
        file_path: Optional specific file to diff (default: all files)
    """
    try:
        diff = await _get_server().git_diff(file_path)
        if not diff:
            return "No unstaged changes."
        return diff[:5000]  # Cap output size
    except Exception as e:
        return f"Error: {e}"


@tool
async def git_stage(files: list[str]) -> str:
    """Stage files for the next git commit.

    Args:
        files: List of file paths to stage (e.g. ["src/App.tsx", "src/utils.ts"])
    """
    try:
        result = await _get_server().git_stage(files)
        return f"Staged {len(result['staged_files'])} files: {', '.join(result['staged_files'])}"
    except Exception as e:
        return f"Error: {e}"


@tool
async def git_commit(message: str) -> str:
    """Commit all staged changes with the given message.

    Make sure to stage files with git_stage first.

    Args:
        message: Commit message describing the changes
    """
    try:
        result = await _get_server().git_commit(message)
        if result.get("error"):
            return f"Error: {result['error']}"
        return (
            f"Committed {result['commit_hash'][:8]}: {result['message']}\n"
            f"Files changed: {', '.join(result['files_changed'])}"
        )
    except Exception as e:
        return f"Error: {e}"


@tool
async def git_create_branch(branch_name: str) -> str:
    """Create and checkout a new git branch.

    Use this to isolate changes for a feature before making modifications.

    Args:
        branch_name: Name for the new branch (e.g. "feature/add-dark-mode")
    """
    try:
        result = await _get_server().git_create_branch(branch_name)
        return (
            f"Created and checked out branch '{result['branch_name']}'\n"
            f"Base: {result['base_branch']} @ {result['base_commit'][:8] if result['base_commit'] else 'initial'}"
        )
    except Exception as e:
        return f"Error: {e}"


@tool
async def git_log(n: int = 10) -> str:
    """Show recent git commit history.

    Args:
        n: Number of commits to show (default 10)
    """
    try:
        commits = await _get_server().git_log(n)
        if not commits:
            return "No commits yet."
        lines = []
        for c in commits:
            lines.append(f"{c['hash']} {c['message']} ({c['author']}, {c['date']})")
        return "\n".join(lines)
    except Exception as e:
        return f"Error: {e}"
