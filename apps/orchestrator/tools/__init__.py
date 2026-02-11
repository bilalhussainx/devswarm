"""Tool factories that return local or GitHub tools based on session context.

When mode == "local"  → existing local tools (FilesystemServer + GitServer)
When mode == "github" → GitHub API tools (GitHubAPIServer)

Tool names and signatures are identical in both modes so agents need
no prompt changes.
"""

from __future__ import annotations

from langchain_core.tools import BaseTool

from session.context import SwarmSessionContext

# ── Local tool imports (always available) ─────────────────────────────────────

from .file_tools import (
    read_file,
    write_file,
    list_directory,
    search_files,
    read_file_range,
)
from .terminal_tools import run_command, run_tests, install_dependency
from .git_tools import (
    git_status,
    git_diff,
    git_stage,
    git_commit,
    git_create_branch,
    git_log,
)


# ── GitHub tool factory ──────────────────────────────────────────────────────

def _build_github_tools(ctx: SwarmSessionContext) -> tuple[list[BaseTool], list[BaseTool]]:
    """Build file and git tools backed by the GitHub API."""
    from mcp.github_api_server import GitHubAPIServer
    from tools.github_tools import get_github_file_tools, get_github_git_tools

    server = GitHubAPIServer(
        token=ctx.github_token,
        owner=ctx.github_owner,
        repo=ctx.github_repo,
        branch=ctx.github_branch,
    )
    return get_github_file_tools(server), get_github_git_tools(server)


# ── Context-aware tool factories ─────────────────────────────────────────────

def get_all_tools(ctx: SwarmSessionContext | None = None) -> list[BaseTool]:
    """Return every available tool for the given context."""
    if ctx and ctx.mode == "github":
        file_tools, git_tools = _build_github_tools(ctx)
        return file_tools + [run_command, run_tests, install_dependency] + git_tools
    return [
        read_file, write_file, list_directory, search_files, read_file_range,
        run_command, run_tests, install_dependency,
        git_status, git_diff, git_stage, git_commit, git_create_branch, git_log,
    ]


def get_planner_tools(ctx: SwarmSessionContext | None = None) -> list[BaseTool]:
    """Read-only tools for the planner agent."""
    if ctx and ctx.mode == "github":
        file_tools, _ = _build_github_tools(ctx)
        return file_tools  # read_file, list_directory, search_files, read_file_range
    return [read_file, list_directory, search_files, read_file_range]


def get_coder_tools(ctx: SwarmSessionContext | None = None) -> list[BaseTool]:
    """File manipulation + command execution for coder agents."""
    if ctx and ctx.mode == "github":
        file_tools, _ = _build_github_tools(ctx)
        return file_tools + [run_command]
    return [read_file, write_file, list_directory, search_files, read_file_range, run_command]


def get_tester_tools(ctx: SwarmSessionContext | None = None) -> list[BaseTool]:
    """Test execution tools for tester agents."""
    if ctx and ctx.mode == "github":
        file_tools, _ = _build_github_tools(ctx)
        # Only read tools + run_command for testing
        read_tools = [t for t in file_tools if t.name in ("read_file", "read_file_range")]
        return read_tools + [run_tests, run_command]
    return [read_file, read_file_range, run_tests, run_command]


def get_reviewer_tools(ctx: SwarmSessionContext | None = None) -> list[BaseTool]:
    """Read-only tools for reviewer agents."""
    if ctx and ctx.mode == "github":
        file_tools, git_tools = _build_github_tools(ctx)
        read_tools = [t for t in file_tools if t.name in ("read_file", "read_file_range", "search_files")]
        diff_tool = [t for t in git_tools if t.name == "git_diff"]
        return read_tools + diff_tool
    return [read_file, read_file_range, search_files, git_diff]


def get_integrator_tools(ctx: SwarmSessionContext | None = None) -> list[BaseTool]:
    """Git + execution tools for the integrator agent."""
    if ctx and ctx.mode == "github":
        _, git_tools = _build_github_tools(ctx)
        return git_tools + [run_command, run_tests]
    return [
        git_status, git_diff, git_stage, git_commit,
        git_create_branch, git_log, run_command, run_tests,
    ]
