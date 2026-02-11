"""LangChain tool wrappers for GitHub API operations.

These tools have IDENTICAL names and signatures to the local file_tools
and git_tools so that agents work without prompt changes regardless of
whether the session is in local or GitHub mode.

Each factory function accepts a GitHubAPIServer instance and returns
a list of bound tool objects.
"""

from __future__ import annotations

from langchain_core.tools import StructuredTool

from mcp.github_api_server import GitHubAPIServer


def get_github_file_tools(server: GitHubAPIServer) -> list[StructuredTool]:
    """Return file-related tools bound to a GitHub API server."""

    async def _read_file(path: str) -> str:
        """Read the contents of a file at the given path relative to the project root.

        Use this to understand existing code before making changes.
        Returns the full file content as a string.

        Args:
            path: Relative path to the file (e.g. "src/components/Button.tsx")
        """
        try:
            return await server.read_file(path)
        except Exception as e:
            return f"Error: {e}"

    async def _write_file(path: str, content: str) -> str:
        """Write content to a file at the given path relative to the project root.

        Creates the file if it doesn't exist. Commits the change directly to the branch.
        Returns a summary of the write operation.

        Args:
            path: Relative path to the file (e.g. "src/components/Button.tsx")
            content: The full content to write to the file
        """
        try:
            result = await server.write_file(path, content)
            return (
                f"Wrote {result['bytes_written']} bytes to {result['path']}\n"
                f"Commit: {result.get('commit_sha', '')[:8]}"
            )
        except Exception as e:
            return f"Error: {e}"

    async def _list_directory(path: str = ".", recursive: bool = False) -> str:
        """List files and directories at a given path in the project.

        Useful for understanding the project structure before making changes.

        Args:
            path: Relative directory path (default "." for project root)
            recursive: If True, list all files recursively
        """
        try:
            entries = await server.list_directory(path, recursive)
            if not entries:
                return f"Directory '{path}' is empty."
            lines = []
            for entry in entries:
                icon = "\U0001f4c1" if entry["type"] == "directory" else "\U0001f4c4"
                size = f" ({entry['size']} bytes)" if entry["type"] == "file" else ""
                lines.append(f"{icon} {entry['name']}{size}")
            return "\n".join(lines)
        except Exception as e:
            return f"Error: {e}"

    async def _search_files(pattern: str, path: str = ".") -> str:
        """Search for a regex pattern across files in the project.

        Like grep — useful for finding where something is defined or used.
        Returns matching file paths, line numbers, and line content.

        Args:
            pattern: Regular expression to search for
            path: Relative directory to search in (default "." for entire project)
        """
        try:
            results = await server.search_files(pattern, path)
            if not results:
                return f"No matches found for pattern: {pattern}"
            lines = []
            for r in results[:50]:
                lines.append(f"{r['file']}:{r['line_number']}: {r['line_content']}")
            summary = f"Found {len(results)} matches"
            if len(results) > 50:
                summary += " (showing first 50)"
            return f"{summary}\n\n" + "\n".join(lines)
        except Exception as e:
            return f"Error: {e}"

    async def _read_file_range(path: str, start_line: int, end_line: int) -> str:
        """Read a specific range of lines from a file (1-indexed, inclusive).

        Args:
            path: Relative path to the file
            start_line: First line to read (1-indexed)
            end_line: Last line to read (inclusive)
        """
        try:
            content = await server.read_file_range(path, start_line, end_line)
            return f"Lines {start_line}-{end_line} of {path}:\n{content}"
        except Exception as e:
            return f"Error: {e}"

    return [
        StructuredTool.from_function(coroutine=_read_file, name="read_file", description=_read_file.__doc__ or ""),
        StructuredTool.from_function(coroutine=_write_file, name="write_file", description=_write_file.__doc__ or ""),
        StructuredTool.from_function(coroutine=_list_directory, name="list_directory", description=_list_directory.__doc__ or ""),
        StructuredTool.from_function(coroutine=_search_files, name="search_files", description=_search_files.__doc__ or ""),
        StructuredTool.from_function(coroutine=_read_file_range, name="read_file_range", description=_read_file_range.__doc__ or ""),
    ]


def get_github_git_tools(server: GitHubAPIServer) -> list[StructuredTool]:
    """Return git-related tools bound to a GitHub API server."""

    async def _git_status() -> str:
        """Get the current git status of the project.

        Returns the current branch and modified files.
        """
        try:
            result = await server.git_status()
            parts = [f"Branch: {result['branch']}"]
            if result["modified_files"]:
                parts.append(f"Modified: {', '.join(result['modified_files'])}")
            else:
                parts.append("Working tree clean")
            return "\n".join(parts)
        except Exception as e:
            return f"Error: {e}"

    async def _git_diff(file_path: str | None = None) -> str:
        """Get the diff of changes. In GitHub mode, changes are committed directly.

        Args:
            file_path: Optional specific file to diff
        """
        return await server.git_diff(file_path)

    async def _git_stage(files: list[str]) -> str:
        """Stage files for commit. In GitHub mode, files are committed directly via write_file.

        Args:
            files: List of file paths to stage
        """
        result = await server.git_stage(files)
        return f"Staged {len(result['staged_files'])} files: {', '.join(result['staged_files'])}"

    async def _git_commit(message: str) -> str:
        """Commit staged changes. In GitHub mode, changes are committed via write_file.

        Args:
            message: Commit message
        """
        result = await server.git_commit(message)
        if result.get("error"):
            return f"Note: {result['error']}"
        return (
            f"Committed {result['commit_hash'][:8]}: {result['message']}\n"
            f"Files changed: {', '.join(result['files_changed'])}"
        )

    async def _git_create_branch(branch_name: str) -> str:
        """Create and checkout a new git branch.

        Args:
            branch_name: Name for the new branch
        """
        try:
            result = await server.git_create_branch(branch_name)
            return (
                f"Created branch '{result['branch_name']}'\n"
                f"Base: {result['base_branch']} @ {result['base_commit'][:8]}"
            )
        except Exception as e:
            return f"Error: {e}"

    async def _git_log(n: int = 10) -> str:
        """Show recent git commit history.

        Args:
            n: Number of commits to show (default 10)
        """
        try:
            commits = await server.git_log(n)
            if not commits:
                return "No commits yet."
            lines = []
            for c in commits:
                lines.append(f"{c['hash']} {c['message']} ({c['author']}, {c['date']})")
            return "\n".join(lines)
        except Exception as e:
            return f"Error: {e}"

    async def _create_pull_request(
        title: str, body: str, base: str = "main"
    ) -> str:
        """Create a pull request on GitHub.

        Args:
            title: PR title
            body: PR description / body
            base: Base branch to merge into (default "main")
        """
        try:
            result = await server.create_pull_request(title, body, base=base)
            return f"Created PR #{result['number']}: {result['title']}\nURL: {result['url']}"
        except Exception as e:
            return f"Error: {e}"

    return [
        StructuredTool.from_function(coroutine=_git_status, name="git_status", description=_git_status.__doc__ or ""),
        StructuredTool.from_function(coroutine=_git_diff, name="git_diff", description=_git_diff.__doc__ or ""),
        StructuredTool.from_function(coroutine=_git_stage, name="git_stage", description=_git_stage.__doc__ or ""),
        StructuredTool.from_function(coroutine=_git_commit, name="git_commit", description=_git_commit.__doc__ or ""),
        StructuredTool.from_function(coroutine=_git_create_branch, name="git_create_branch", description=_git_create_branch.__doc__ or ""),
        StructuredTool.from_function(coroutine=_git_log, name="git_log", description=_git_log.__doc__ or ""),
        StructuredTool.from_function(coroutine=_create_pull_request, name="create_pull_request", description=_create_pull_request.__doc__ or ""),
    ]
