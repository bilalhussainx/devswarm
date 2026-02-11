"""LangChain tool wrappers for filesystem operations."""

from __future__ import annotations

from langchain_core.tools import tool

from config import settings
from mcp.filesystem_server import FilesystemServer

_server: FilesystemServer | None = None


def _get_server() -> FilesystemServer:
    global _server
    if _server is None:
        _server = FilesystemServer(settings.TARGET_REPO_PATH)
    return _server


@tool
async def read_file(path: str) -> str:
    """Read the contents of a file at the given path relative to the project root.

    Use this to understand existing code before making changes.
    Returns the full file content as a string.

    Args:
        path: Relative path to the file (e.g. "src/components/Button.tsx")
    """
    try:
        return await _get_server().read_file(path)
    except FileNotFoundError as e:
        return f"Error: {e}"
    except PermissionError as e:
        return f"Error: {e}"


@tool
async def write_file(path: str, content: str) -> str:
    """Write content to a file at the given path relative to the project root.

    Creates the file and any parent directories if they don't exist.
    Returns a summary including the unified diff of changes.

    Args:
        path: Relative path to the file (e.g. "src/components/Button.tsx")
        content: The full content to write to the file
    """
    try:
        result = await _get_server().write_file(path, content)
        diff_preview = result["diff"][:2000] if result["diff"] else "(new file)"
        return (
            f"Wrote {result['bytes_written']} bytes to {result['path']}\n"
            f"Diff:\n{diff_preview}"
        )
    except PermissionError as e:
        return f"Error: {e}"


@tool
async def list_directory(path: str = ".", recursive: bool = False) -> str:
    """List files and directories at a given path in the project.

    Useful for understanding the project structure before making changes.
    Excludes node_modules, .git, __pycache__ and other common generated directories.

    Args:
        path: Relative directory path (default "." for project root)
        recursive: If True, list all files recursively
    """
    try:
        entries = await _get_server().list_directory(path, recursive)
        if not entries:
            return f"Directory '{path}' is empty."
        lines = []
        for entry in entries:
            icon = "📁" if entry["type"] == "directory" else "📄"
            size = f" ({entry['size']} bytes)" if entry["type"] == "file" else ""
            lines.append(f"{icon} {entry['name']}{size}")
        return "\n".join(lines)
    except (NotADirectoryError, FileNotFoundError, PermissionError) as e:
        return f"Error: {e}"


@tool
async def search_files(pattern: str, path: str = ".") -> str:
    """Search for a regex pattern across files in the project.

    Like grep — useful for finding where something is defined or used.
    Returns matching file paths, line numbers, and line content.

    Args:
        pattern: Regular expression to search for (e.g. "function handleClick" or "import.*Button")
        path: Relative directory to search in (default "." for entire project)
    """
    try:
        results = await _get_server().search_files(pattern, path)
        if not results:
            return f"No matches found for pattern: {pattern}"
        lines = []
        for r in results[:50]:  # Limit displayed results
            lines.append(f"{r['file']}:{r['line_number']}: {r['line_content']}")
        summary = f"Found {len(results)} matches"
        if len(results) > 50:
            summary += f" (showing first 50)"
        return f"{summary}\n\n" + "\n".join(lines)
    except (ValueError, FileNotFoundError, PermissionError) as e:
        return f"Error: {e}"


@tool
async def read_file_range(path: str, start_line: int, end_line: int) -> str:
    """Read a specific range of lines from a file (1-indexed, inclusive).

    Useful for examining a specific function or section without reading the entire file.

    Args:
        path: Relative path to the file
        start_line: First line to read (1-indexed)
        end_line: Last line to read (inclusive)
    """
    try:
        content = await _get_server().read_file_range(path, start_line, end_line)
        return f"Lines {start_line}-{end_line} of {path}:\n{content}"
    except (FileNotFoundError, ValueError, PermissionError) as e:
        return f"Error: {e}"
