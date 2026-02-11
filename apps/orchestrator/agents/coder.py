"""Coder Agent — implements individual coding subtasks."""

from __future__ import annotations

import logging
import re

from agents.base_agent import BaseAgent
from models.task import SubTask

logger = logging.getLogger("devswarm")

CODER_SYSTEM_PROMPT = """\
You are DevSwarm's Coder Agent. You implement specific coding subtasks.

CRITICAL RULES — READ CAREFULLY:
1. You MUST output the COMPLETE modified file content for every file you change.
2. Each file MUST be in a fenced code block with the file path on the line BEFORE it.
3. Write COMPLETE files — not patches, not diffs, not snippets.
4. Follow existing code patterns, naming conventions, and style exactly.
5. Preserve all existing imports, exports, and functionality not related to your change.
6. Do NOT use placeholders like "..." or "// rest of the code" — write the FULL file.

OUTPUT FORMAT — you MUST follow this EXACTLY:

File: `path/to/file.ext`
```tsx
// complete file content here
```

After all file changes, output a JSON summary:
```json
{
  "files_changed": [
    {"path": "path/to/file.ext", "action": "modified"}
  ],
  "notes": "Brief summary of what you implemented"
}
```
"""


class CoderAgent(BaseAgent):
    """Implements a single coding subtask."""

    def _build_system_prompt(self) -> str:
        return CODER_SYSTEM_PROMPT

    async def _execute(self, task: SubTask, context: dict | None = None) -> dict:
        context = context or {}

        await self.emit_event(
            "task_started",
            data={"title": task.title},
            message=f"Starting: {task.title}",
            task_id=task.id,
        )

        # Build context-rich user message
        files_section = ""
        if task.files_to_modify:
            files_section = (
                "\n\nFiles you should modify/create:\n"
                + "\n".join(f"- {f}" for f in task.files_to_modify)
            )

        # Include ACTUAL file contents from codebase analysis
        file_contents_section = ""
        codebase_files = context.get("codebase_files", {})
        if codebase_files:
            parts = []
            relevant_files = task.files_to_modify if task.files_to_modify else list(codebase_files.keys())
            for fpath in relevant_files:
                content = codebase_files.get(fpath)
                if content is not None:
                    parts.append(f"--- {fpath} ---\n{content}")
            # Also include a few other files for context
            for fpath, content in codebase_files.items():
                if fpath not in relevant_files and len(parts) < 8:
                    parts.append(f"--- {fpath} (context) ---\n{content}")
            if parts:
                file_contents_section = (
                    "\n\nCURRENT FILE CONTENTS (modify these):\n"
                    + "\n\n".join(parts)
                )

        if not file_contents_section:
            analysis = context.get("codebase_analysis", {})
            if isinstance(analysis, dict):
                ft = analysis.get("file_tree", "")
                if ft:
                    file_contents_section += f"\n\nProject structure:\n{ft}"
                for fpath, content in analysis.get("files", {}).items():
                    file_contents_section += f"\n\n--- {fpath} ---\n{content}"

        prior_changes = context.get("prior_code_changes", [])
        prior_section = ""
        if prior_changes:
            snippets = []
            for change in prior_changes[-5:]:
                snippets.append(
                    f"--- {change.get('file_path', '?')} ---\n"
                    f"{change.get('diff', '')[:1000]}"
                )
            prior_section = (
                "\n\nRecent changes by other agents:\n"
                + "\n".join(snippets)
            )

        user_msg = (
            f"Subtask: {task.title}\n\n"
            f"Description:\n{task.description}"
            f"{files_section}"
            f"{file_contents_section}"
            f"{prior_section}\n\n"
            "IMPORTANT: Output the COMPLETE modified file content for each file, "
            "with `File: path/to/file` on the line before each code block. "
            "Then output your JSON summary."
        )

        logger.info(f"[coder] Prompt length: {len(user_msg)} chars")

        raw_output = await self._run_agent_loop(user_msg, task_id=task.id)

        # ── Fallback: if the agent loop didn't write files, try extracting ──
        # In GitHub mode, write_file auto-commits so no local checks needed.
        # In local mode, check git status and try aggressive extraction.
        mode = context.get("mode", "local")

        if mode != "github":
            from mcp.git_server import GitServer
            from config import settings

            git = GitServer(settings.TARGET_REPO_PATH)
            status = await git.git_status()
            disk_modified = status.get("modified_files", [])
            disk_untracked = status.get("untracked_files", [])

            if not disk_modified and not disk_untracked:
                logger.info("[coder] No disk changes after agent loop — trying aggressive extraction")
                await self._aggressive_file_extraction(
                    raw_output, task.files_to_modify, codebase_files, task.id
                )
        else:
            logger.info("[coder] GitHub mode — skipping local git status check (write_file auto-commits)")

        # Parse result summary (with repair)
        try:
            result = self._extract_json(raw_output)
        except ValueError:
            result = {"files_changed": [], "notes": raw_output[:2000]}

        # Emit code_diff_generated for each changed file
        for fc in result.get("files_changed", []):
            await self.emit_event(
                "code_diff_generated",
                data={
                    "file_path": fc.get("path", ""),
                    "diff": fc.get("diff", ""),
                    "old_content": fc.get("old_content", ""),
                    "new_content": fc.get("new_content", ""),
                },
                message=f"Modified {fc.get('path', '')}",
                task_id=task.id,
            )

        await self.emit_event(
            "task_completed",
            data=result,
            message=f"Completed: {task.title}",
            task_id=task.id,
        )

        return result

    async def _aggressive_file_extraction(
        self,
        text: str,
        files_to_modify: list[str],
        codebase_files: dict[str, str],
        task_id: str | None,
    ) -> None:
        """Last-resort extraction: match code blocks to target files.

        Strategy:
        1. Extract ALL non-JSON code blocks from the text
        2. Try to match each block to a file in files_to_modify by:
           a. File path mentioned near the block
           b. Language extension matching
           c. Positional matching (1st block → 1st file)
        3. Only write if the block looks like a complete file (has enough content)
        """
        # Find all fenced code blocks (excluding json)
        code_blocks: list[tuple[str, str]] = []  # (language, content)
        for match in re.finditer(r"```(\w*)\s*\n(.*?)```", text, re.DOTALL):
            lang = match.group(1).strip().lower()
            content = match.group(2)
            if lang == "json" or len(content.strip()) < 30:
                continue
            code_blocks.append((lang, content))

        if not code_blocks:
            logger.info("[coder] Aggressive extraction: no code blocks found in output")
            return

        logger.info(
            f"[coder] Aggressive extraction: {len(code_blocks)} code blocks, "
            f"{len(files_to_modify)} target files"
        )

        # Map language hints to file extensions
        LANG_TO_EXT = {
            "css": [".css", ".scss"],
            "scss": [".scss", ".css"],
            "tsx": [".tsx"],
            "ts": [".ts", ".tsx"],
            "jsx": [".jsx"],
            "js": [".js", ".jsx"],
            "typescript": [".ts", ".tsx"],
            "javascript": [".js", ".jsx"],
            "python": [".py"],
            "py": [".py"],
            "html": [".html"],
            "json": [".json"],
            "yaml": [".yaml", ".yml"],
        }

        matched: list[tuple[str, str]] = []  # (file_path, content)
        used_files = set()
        used_blocks = set()

        # Pass 1: Match by file path mentioned in surrounding text
        for i, (lang, content) in enumerate(code_blocks):
            block_start = text.find(f"```{lang}\n{content[:50]}")
            if block_start == -1:
                block_start = text.find(content[:50])
            if block_start == -1:
                continue

            pre_text = text[max(0, block_start - 500):block_start]
            for fpath in files_to_modify:
                if fpath in used_files:
                    continue
                # Check if the file path or filename appears before the code block
                fname = fpath.rsplit("/", 1)[-1]
                if fname in pre_text or fpath in pre_text:
                    matched.append((fpath, content))
                    used_files.add(fpath)
                    used_blocks.add(i)
                    logger.info(f"[coder] Matched block {i} to {fpath} (name found in pre-text)")
                    break

        # Pass 2: Match by language → extension
        for i, (lang, content) in enumerate(code_blocks):
            if i in used_blocks:
                continue
            exts = LANG_TO_EXT.get(lang, [])
            for fpath in files_to_modify:
                if fpath in used_files:
                    continue
                fext = "." + fpath.rsplit(".", 1)[-1].lower() if "." in fpath else ""
                if fext in exts:
                    matched.append((fpath, content))
                    used_files.add(fpath)
                    used_blocks.add(i)
                    logger.info(f"[coder] Matched block {i} to {fpath} (extension match: {lang} → {fext})")
                    break

        # Pass 3: Positional matching (last resort)
        remaining_files = [f for f in files_to_modify if f not in used_files]
        remaining_blocks = [(i, b) for i, b in enumerate(code_blocks) if i not in used_blocks]
        for (file_path, (idx, (lang, content))) in zip(remaining_files, remaining_blocks):
            matched.append((file_path, content))
            logger.info(f"[coder] Matched block {idx} to {file_path} (positional)")

        if not matched:
            logger.info("[coder] Aggressive extraction: no matches found")
            return

        # Execute the writes
        for fpath, content in matched:
            # Validate: content should be substantially different from original
            original = codebase_files.get(fpath, "")
            if content.strip() == original.strip():
                logger.info(f"[coder] Skipping {fpath} — content unchanged")
                continue

            # Content should look like a complete file, not a fragment
            content_clean = content.rstrip()

            logger.info(f"[coder] Writing {fpath} ({len(content_clean)} chars)")

            tool_call_id = f"fallback-{fpath}"

            await self.emit_event(
                "agent_tool_call",
                data={
                    "tool_call_id": tool_call_id,
                    "tool_name": "write_file",
                    "tool_input": {"path": fpath},
                },
                message=f"Writing {fpath} (extracted from LLM output)",
                task_id=task_id,
            )

            result = await self._execute_tool(
                "write_file",
                {"path": fpath, "content": content_clean},
            )

            await self.emit_event(
                "agent_tool_result",
                data={
                    "tool_call_id": tool_call_id,
                    "tool_name": "write_file",
                    "tool_output": {"result": result[:2000]},
                },
                message=f"write_file → {fpath}",
                task_id=task_id,
            )

            logger.info(f"[coder] Write result for {fpath}: {result[:200]}")
