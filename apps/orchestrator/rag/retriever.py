"""LangChain tool for semantic codebase search via ChromaDB."""

from __future__ import annotations

from langchain_core.tools import StructuredTool

from rag.ingest import CodebaseIngester


def create_semantic_search_tool(repo_key: str) -> StructuredTool:
    """Create a semantic search tool bound to a specific repo's ChromaDB collection."""
    ingester = CodebaseIngester(repo_key)

    async def _search_codebase_semantic(query: str, n_results: int = 10) -> str:
        """Search the codebase using semantic similarity.

        Finds code snippets that are conceptually related to the query,
        even if they don't contain the exact keywords. Useful for finding
        implementations, patterns, or related functionality.

        Args:
            query: Natural language description of what you're looking for
                   (e.g. "settings component", "authentication logic", "database connection")
            n_results: Number of results to return (default 10)
        """
        results = ingester.search(query, n_results=min(n_results, 20))

        if not results:
            return f"No semantic matches found for: {query}"

        lines = [f"Found {len(results)} semantic matches:\n"]
        for r in results:
            score = f"{r['score']:.2f}" if r['score'] else "?"
            lines.append(
                f"--- {r['file_path']}:{r['start_line']}-{r['end_line']} "
                f"[{r['chunk_type']}] (score: {score})"
            )
            # Show first 500 chars of content
            preview = r["content"][:500]
            if len(r["content"]) > 500:
                preview += "\n... (truncated)"
            lines.append(preview)
            lines.append("")

        return "\n".join(lines)

    return StructuredTool.from_function(
        coroutine=_search_codebase_semantic,
        name="search_codebase_semantic",
        description=_search_codebase_semantic.__doc__ or "",
    )
