"""Code-aware text chunking for codebase ingestion.

Splits source files at function/class boundaries where possible,
falling back to line-based chunking for other file types.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class CodeChunk:
    file_path: str
    content: str
    start_line: int
    end_line: int
    chunk_type: str  # "function", "class", "block", "file"


# Patterns for detecting function/class boundaries
_BOUNDARY_PATTERNS = {
    ".py": re.compile(
        r"^(class\s+\w+|def\s+\w+|async\s+def\s+\w+)", re.MULTILINE
    ),
    ".ts": re.compile(
        r"^(export\s+)?(async\s+)?function\s+\w+|^(export\s+)?(default\s+)?class\s+\w+|^(export\s+)?const\s+\w+\s*=\s*(async\s+)?\(",
        re.MULTILINE,
    ),
    ".tsx": re.compile(
        r"^(export\s+)?(async\s+)?function\s+\w+|^(export\s+)?(default\s+)?class\s+\w+|^(export\s+)?const\s+\w+\s*=\s*(async\s+)?\(",
        re.MULTILINE,
    ),
    ".js": re.compile(
        r"^(export\s+)?(async\s+)?function\s+\w+|^(export\s+)?class\s+\w+",
        re.MULTILINE,
    ),
    ".jsx": re.compile(
        r"^(export\s+)?(async\s+)?function\s+\w+|^(export\s+)?class\s+\w+",
        re.MULTILINE,
    ),
}

# Max chunk size in characters
MAX_CHUNK_SIZE = 2000
MIN_CHUNK_SIZE = 100


def chunk_file(file_path: str, content: str) -> list[CodeChunk]:
    """Split a file into semantically meaningful chunks."""
    if not content.strip():
        return []

    # Determine file extension
    ext = ""
    for e in _BOUNDARY_PATTERNS:
        if file_path.endswith(e):
            ext = e
            break

    if ext and len(content) > MAX_CHUNK_SIZE:
        chunks = _chunk_by_boundaries(file_path, content, ext)
        if chunks:
            return chunks

    # Fall back to line-based chunking
    return _chunk_by_lines(file_path, content)


def _chunk_by_boundaries(
    file_path: str, content: str, ext: str
) -> list[CodeChunk]:
    """Split at function/class definitions."""
    pattern = _BOUNDARY_PATTERNS[ext]
    lines = content.split("\n")

    # Find boundary line numbers
    boundaries: list[int] = []
    for i, line in enumerate(lines):
        if pattern.match(line.strip()):
            boundaries.append(i)

    if not boundaries:
        return []

    chunks: list[CodeChunk] = []

    # Add header (imports, etc.) before first boundary
    if boundaries[0] > 0:
        header = "\n".join(lines[: boundaries[0]])
        if header.strip():
            chunks.append(
                CodeChunk(
                    file_path=file_path,
                    content=header,
                    start_line=1,
                    end_line=boundaries[0],
                    chunk_type="block",
                )
            )

    # Split at each boundary
    for idx, start in enumerate(boundaries):
        end = boundaries[idx + 1] if idx + 1 < len(boundaries) else len(lines)
        chunk_content = "\n".join(lines[start:end])

        # If chunk is too large, sub-split by lines
        if len(chunk_content) > MAX_CHUNK_SIZE * 2:
            sub_chunks = _chunk_by_lines(
                file_path, chunk_content, start_offset=start
            )
            chunks.extend(sub_chunks)
        elif chunk_content.strip():
            chunk_type = "class" if "class " in lines[start] else "function"
            chunks.append(
                CodeChunk(
                    file_path=file_path,
                    content=chunk_content,
                    start_line=start + 1,
                    end_line=end,
                    chunk_type=chunk_type,
                )
            )

    return _merge_small_chunks(chunks)


def _chunk_by_lines(
    file_path: str, content: str, start_offset: int = 0
) -> list[CodeChunk]:
    """Fall back to splitting every N lines."""
    lines = content.split("\n")
    chunk_lines = MAX_CHUNK_SIZE // 80  # ~25 lines per chunk

    chunks: list[CodeChunk] = []
    for i in range(0, len(lines), chunk_lines):
        chunk_content = "\n".join(lines[i : i + chunk_lines])
        if chunk_content.strip():
            chunks.append(
                CodeChunk(
                    file_path=file_path,
                    content=chunk_content,
                    start_line=start_offset + i + 1,
                    end_line=start_offset + min(i + chunk_lines, len(lines)),
                    chunk_type="block",
                )
            )

    return _merge_small_chunks(chunks)


def _merge_small_chunks(chunks: list[CodeChunk]) -> list[CodeChunk]:
    """Fold chunks under MIN_CHUNK_SIZE into a neighbour instead of dropping them.

    Dropping them meant short functions and small files (a 3-line config, a
    one-line helper) never reached the vector index.
    """
    merged: list[CodeChunk] = []
    for chunk in chunks:
        prev = merged[-1] if merged else None
        too_small = len(chunk.content.strip()) < MIN_CHUNK_SIZE
        prev_small = prev is not None and len(prev.content.strip()) < MIN_CHUNK_SIZE
        fits = prev is not None and len(prev.content) + len(chunk.content) + 1 <= MAX_CHUNK_SIZE
        if (
            prev is not None
            and (too_small or prev_small)
            and fits
            and prev.end_line + 1 >= chunk.start_line
        ):
            # Keep the label of the substantial part ("function", "class").
            main = chunk if (prev_small and not too_small) else prev
            merged[-1] = CodeChunk(
                file_path=prev.file_path,
                content=f"{prev.content}\n{chunk.content}",
                start_line=prev.start_line,
                end_line=chunk.end_line,
                chunk_type=main.chunk_type,
            )
        else:
            merged.append(chunk)
    return merged
