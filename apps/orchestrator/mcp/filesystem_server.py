from __future__ import annotations

import difflib
import fnmatch
import os
import re
from datetime import datetime, timezone
from pathlib import Path

import aiofiles


class FilesystemServer:
    """Async filesystem operations scoped to a target repository."""

    EXCLUDED_DIRS = {
        "node_modules",
        ".git",
        "__pycache__",
        ".next",
        ".venv",
        "venv",
        "dist",
        ".turbo",
        "coverage",
        ".pytest_cache",
        "egg-info",
    }

    def __init__(self, repo_path: str) -> None:
        self._root = Path(repo_path).resolve()

    # ── Path safety ─────────────────────────────────────────────────────

    def _safe_path(self, relative: str) -> Path:
        """Resolve a relative path and ensure it stays within the repo root."""
        resolved = (self._root / relative).resolve()
        if not str(resolved).startswith(str(self._root)):
            raise PermissionError(
                f"Path traversal blocked: '{relative}' resolves outside the target repo"
            )
        return resolved

    def _relative_to_root(self, absolute: Path) -> str:
        return str(absolute.relative_to(self._root)).replace("\\", "/")

    # ── 1. read_file ────────────────────────────────────────────────────

    async def read_file(self, path: str) -> str:
        """Read and return the full content of a file."""
        target = self._safe_path(path)
        if not target.is_file():
            raise FileNotFoundError(f"File not found: {path}")
        async with aiofiles.open(target, mode="r", encoding="utf-8", errors="replace") as f:
            return await f.read()

    # ── 2. write_file ───────────────────────────────────────────────────

    async def write_file(self, path: str, content: str) -> dict:
        """Write content to a file, creating parent dirs as needed.

        Returns {path, bytes_written, diff} where diff is a unified diff
        against the previous content (empty string if new file).
        """
        target = self._safe_path(path)

        # Read previous content for diffing
        old_content = ""
        if target.is_file():
            async with aiofiles.open(
                target, mode="r", encoding="utf-8", errors="replace"
            ) as f:
                old_content = await f.read()

        # Ensure parent directories exist
        target.parent.mkdir(parents=True, exist_ok=True)

        # Write new content
        async with aiofiles.open(target, mode="w", encoding="utf-8") as f:
            await f.write(content)

        # Generate unified diff
        diff = difflib.unified_diff(
            old_content.splitlines(keepends=True),
            content.splitlines(keepends=True),
            fromfile=f"a/{path}",
            tofile=f"b/{path}",
        )
        diff_str = "".join(diff)

        return {
            "path": path,
            "bytes_written": len(content.encode("utf-8")),
            "diff": diff_str,
        }

    # ── 3. list_directory ───────────────────────────────────────────────

    async def list_directory(
        self, path: str = ".", recursive: bool = False
    ) -> list[dict]:
        """List files and directories at a path.

        Returns [{name, type, size, modified}].
        Excludes node_modules, .git, __pycache__, etc.
        """
        target = self._safe_path(path)
        if not target.is_dir():
            raise NotADirectoryError(f"Not a directory: {path}")

        results: list[dict] = []

        if recursive:
            for root_dir, dirs, files in os.walk(target):
                # Filter excluded directories in-place so os.walk skips them
                dirs[:] = [
                    d
                    for d in dirs
                    if d not in self.EXCLUDED_DIRS
                    and not any(d.endswith(ex) for ex in (".egg-info",))
                ]
                for name in dirs + files:
                    full = Path(root_dir) / name
                    results.append(self._entry_info(full))
        else:
            for entry in sorted(target.iterdir()):
                if entry.name in self.EXCLUDED_DIRS:
                    continue
                results.append(self._entry_info(entry))

        return results

    def _entry_info(self, p: Path) -> dict:
        try:
            stat = p.stat()
            return {
                "name": self._relative_to_root(p),
                "type": "directory" if p.is_dir() else "file",
                "size": stat.st_size if p.is_file() else 0,
                "modified": datetime.fromtimestamp(
                    stat.st_mtime, tz=timezone.utc
                ).isoformat(),
            }
        except OSError:
            return {
                "name": self._relative_to_root(p),
                "type": "unknown",
                "size": 0,
                "modified": "",
            }

    # ── 4. search_files ─────────────────────────────────────────────────

    async def search_files(
        self, pattern: str, path: str = "."
    ) -> list[dict]:
        """Grep-like regex search across files in the repo.

        Returns [{file, line_number, line_content, match}].
        """
        target = self._safe_path(path)
        if not target.exists():
            raise FileNotFoundError(f"Path not found: {path}")

        try:
            regex = re.compile(pattern)
        except re.error as e:
            raise ValueError(f"Invalid regex pattern: {e}")

        results: list[dict] = []
        max_results = 200  # cap to avoid huge payloads

        files_to_search: list[Path] = []
        if target.is_file():
            files_to_search.append(target)
        else:
            for root_dir, dirs, files in os.walk(target):
                dirs[:] = [d for d in dirs if d not in self.EXCLUDED_DIRS]
                for fname in files:
                    files_to_search.append(Path(root_dir) / fname)

        for file_path in files_to_search:
            if len(results) >= max_results:
                break
            # Skip binary files by extension
            if file_path.suffix in {
                ".png", ".jpg", ".jpeg", ".gif", ".ico", ".woff", ".woff2",
                ".ttf", ".eot", ".mp4", ".mp3", ".zip", ".tar", ".gz",
                ".lock", ".map",
            }:
                continue
            try:
                async with aiofiles.open(
                    file_path, mode="r", encoding="utf-8", errors="ignore"
                ) as f:
                    lines = await f.readlines()
                for i, line in enumerate(lines, start=1):
                    m = regex.search(line)
                    if m:
                        results.append(
                            {
                                "file": self._relative_to_root(file_path),
                                "line_number": i,
                                "line_content": line.rstrip("\n\r"),
                                "match": m.group(0),
                            }
                        )
                        if len(results) >= max_results:
                            break
            except (OSError, UnicodeDecodeError):
                continue

        return results

    # ── 5. read_file_range ──────────────────────────────────────────────

    async def read_file_range(
        self, path: str, start_line: int, end_line: int
    ) -> str:
        """Read a specific line range from a file (1-indexed, inclusive)."""
        target = self._safe_path(path)
        if not target.is_file():
            raise FileNotFoundError(f"File not found: {path}")

        if start_line < 1:
            raise ValueError("start_line must be >= 1")
        if end_line < start_line:
            raise ValueError("end_line must be >= start_line")

        async with aiofiles.open(
            target, mode="r", encoding="utf-8", errors="replace"
        ) as f:
            lines = await f.readlines()

        # Clamp to actual file length
        end_line = min(end_line, len(lines))
        selected = lines[start_line - 1 : end_line]
        return "".join(selected)
