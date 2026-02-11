"""Codebase ingestion into ChromaDB for semantic search.

Supports both local repo walk and GitHub API fetch.
"""

from __future__ import annotations

import fnmatch
import hashlib
import os
from pathlib import Path

from config import settings
from rag.chunking import chunk_file, CodeChunk

# File extensions to ingest
_CODE_EXTENSIONS = {
    ".py", ".ts", ".tsx", ".js", ".jsx", ".java", ".go", ".rs",
    ".css", ".scss", ".html", ".sql", ".prisma", ".yaml", ".yml",
    ".toml", ".json", ".md", ".txt", ".cfg", ".sh", ".bash",
}

# Directories to skip
_SKIP_DIRS = {
    "node_modules", ".git", "__pycache__", ".next", "dist", "build",
    ".venv", "venv", ".tox", ".mypy_cache", ".pytest_cache",
    "chroma_data", ".vscode", ".idea",
}

# Max file size to ingest (100KB)
_MAX_FILE_SIZE = 100_000


def _get_client():
    """Lazy import chromadb to avoid startup crashes on Python 3.14."""
    import chromadb
    return chromadb.PersistentClient(path=settings.CHROMA_PERSIST_DIR)


def _collection_name(repo_key: str) -> str:
    """Sanitize repo key into a valid collection name."""
    safe = repo_key.replace("/", "_").replace("\\", "_").replace(".", "_")
    return f"repo_{safe}"[:63]


class CodebaseIngester:
    """Ingest a codebase into ChromaDB for semantic search."""

    def __init__(self, repo_key: str) -> None:
        self.repo_key = repo_key
        self.client = _get_client()
        self.collection = self.client.get_or_create_collection(
            name=_collection_name(repo_key),
            metadata={"hnsw:space": "cosine"},
        )

    async def ingest_local(self, repo_path: str) -> int:
        """Walk a local directory and ingest all code files."""
        root = Path(repo_path)
        chunks: list[CodeChunk] = []

        for dirpath, dirnames, filenames in os.walk(root):
            # Skip directories
            dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]

            for filename in filenames:
                filepath = Path(dirpath) / filename
                ext = filepath.suffix.lower()

                if ext not in _CODE_EXTENSIONS:
                    continue

                try:
                    stat = filepath.stat()
                    if stat.st_size > _MAX_FILE_SIZE or stat.st_size == 0:
                        continue

                    content = filepath.read_text(encoding="utf-8", errors="ignore")
                    rel_path = str(filepath.relative_to(root)).replace("\\", "/")
                    file_chunks = chunk_file(rel_path, content)
                    chunks.extend(file_chunks)
                except (OSError, UnicodeDecodeError):
                    continue

        return self._upsert_chunks(chunks)

    async def ingest_github(
        self, server: "GitHubAPIServer"  # noqa: F821
    ) -> int:
        """Ingest a GitHub repo via API."""
        tree = await server._list_tree_recursive()
        chunks: list[CodeChunk] = []

        for entry in tree:
            if entry["type"] != "file":
                continue
            path = entry["name"]
            ext = os.path.splitext(path)[1].lower()

            if ext not in _CODE_EXTENSIONS:
                continue
            if entry.get("size", 0) > _MAX_FILE_SIZE:
                continue
            if any(skip in path for skip in _SKIP_DIRS):
                continue

            try:
                content = await server.read_file(path)
                file_chunks = chunk_file(path, content)
                chunks.extend(file_chunks)
            except Exception:
                continue

        return self._upsert_chunks(chunks)

    def _upsert_chunks(self, chunks: list[CodeChunk]) -> int:
        """Upsert chunks into ChromaDB. Returns count of chunks added."""
        if not chunks:
            return 0

        ids: list[str] = []
        documents: list[str] = []
        metadatas: list[dict] = []

        for chunk in chunks:
            # Use content hash as ID for deduplication
            chunk_id = hashlib.md5(
                f"{chunk.file_path}:{chunk.start_line}:{chunk.content}".encode()
            ).hexdigest()

            ids.append(chunk_id)
            documents.append(chunk.content)
            metadatas.append(
                {
                    "file_path": chunk.file_path,
                    "start_line": chunk.start_line,
                    "end_line": chunk.end_line,
                    "chunk_type": chunk.chunk_type,
                }
            )

        # Upsert in batches of 100
        batch_size = 100
        for i in range(0, len(ids), batch_size):
            self.collection.upsert(
                ids=ids[i : i + batch_size],
                documents=documents[i : i + batch_size],
                metadatas=metadatas[i : i + batch_size],
            )

        return len(ids)

    def search(self, query: str, n_results: int = 10) -> list[dict]:
        """Search the codebase for semantically similar chunks."""
        results = self.collection.query(
            query_texts=[query],
            n_results=n_results,
        )

        matches: list[dict] = []
        if results and results["documents"]:
            for i, doc in enumerate(results["documents"][0]):
                meta = results["metadatas"][0][i] if results["metadatas"] else {}
                distance = results["distances"][0][i] if results["distances"] else 0
                matches.append(
                    {
                        "content": doc,
                        "file_path": meta.get("file_path", ""),
                        "start_line": meta.get("start_line", 0),
                        "end_line": meta.get("end_line", 0),
                        "chunk_type": meta.get("chunk_type", ""),
                        "score": 1 - distance,  # Convert distance to similarity
                    }
                )

        return matches

    def clear(self) -> None:
        """Delete the collection and recreate it."""
        self.client.delete_collection(_collection_name(self.repo_key))
        self.collection = self.client.get_or_create_collection(
            name=_collection_name(self.repo_key),
            metadata={"hnsw:space": "cosine"},
        )
