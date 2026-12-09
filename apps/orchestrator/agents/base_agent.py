"""Abstract base class for all DevSwarm agents."""

from __future__ import annotations

import abc
import asyncio
import json
import logging
import re
import uuid
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool

from agents.event_emitter import EventEmitter
from llm.provider import create_llm
from models.task import SubTask

logger = logging.getLogger("devswarm")

# Retry configuration
MAX_LLM_RETRIES = 3
RETRY_BACKOFF_BASE = 2  # seconds

# File extensions we recognize for code extraction
CODE_EXTENSIONS = {
    "tsx", "ts", "jsx", "js", "py", "css", "scss", "html", "json",
    "yaml", "yml", "toml", "md", "txt", "sql", "sh", "bash",
    "vue", "svelte", "go", "rs", "java", "kt", "swift", "rb",
}


class BaseAgent(abc.ABC):
    """Base class that every DevSwarm agent inherits from.

    Provides:
    - LLM setup with tool binding
    - Event emission helpers (thinking, tool_call, tool_result)
    - An abstract ``run()`` method that subclasses implement
    - LLM retry with exponential backoff
    - Malformed JSON repair
    - Safe execution wrapper that catches and reports failures
    - Text-to-tool fallback for models without structured tool calling
    """

    def __init__(
        self,
        agent_id: str,
        agent_type: str,
        tools: list[BaseTool],
        event_emitter: EventEmitter,
    ) -> None:
        self.agent_id = agent_id
        self.agent_type = agent_type
        self.tools = tools
        self.event_emitter = event_emitter

        self.llm = create_llm()

        # Build a name→tool lookup for execution
        self._tools_by_name: dict[str, BaseTool] = {t.name: t for t in tools}

        # Bind tools to the LLM so it can generate tool-call messages
        if tools:
            self.llm_with_tools = self.llm.bind_tools(tools)
        else:
            self.llm_with_tools = self.llm

    # ── Abstract interface ──────────────────────────────────────────────

    @abc.abstractmethod
    async def _execute(self, task: SubTask, context: dict) -> dict:
        """Core execution logic. Subclasses implement this instead of run()."""
        ...

    @abc.abstractmethod
    def _build_system_prompt(self) -> str:
        """Return the agent-specific system prompt."""
        ...

    # ── Safe run() wrapper ──────────────────────────────────────────────

    async def run(self, task: SubTask | None = None, context: dict | None = None) -> dict:
        """Execute the agent with full error handling.

        Catches any unhandled exception, emits a ``task_failed`` event,
        and returns a failure result so the graph can route accordingly.
        """
        context = context or {}
        task_id = task.id if task else None

        try:
            return await self._execute(task, context)
        except asyncio.CancelledError:
            raise  # Let cancellation propagate
        except Exception as e:
            error_msg = f"{self.agent_type} agent {self.agent_id} failed: {e}"
            await self.emit_event(
                "task_failed",
                data={"error": str(e), "error_type": type(e).__name__},
                message=error_msg,
                task_id=task_id,
            )
            return {
                "error": str(e),
                "error_type": type(e).__name__,
                "agent_id": self.agent_id,
                "success": False,
            }

    # ── Event helpers ───────────────────────────────────────────────────

    async def emit_event(
        self,
        event_type: str,
        data: dict | None = None,
        message: str = "",
        task_id: str | None = None,
    ) -> None:
        try:
            await self.event_emitter.emit(
                event_type,
                agent_id=self.agent_id,
                agent_type=self.agent_type,
                task_id=task_id,
                data=data,
                message=message,
            )
        except Exception:
            # Never let event emission failures crash the agent
            pass

    async def think(self, reasoning: str, task_id: str | None = None) -> None:
        """Emit an agent_thinking event for live reasoning display."""
        await self.emit_event(
            "agent_thinking",
            data={"chunk": reasoning},
            message=reasoning,
            task_id=task_id,
        )

    # ── LLM invocation with retry ───────────────────────────────────────

    async def _invoke_llm_with_retry(
        self, messages: list[Any]
    ) -> AIMessage:
        """Invoke the LLM with exponential backoff retry on transient errors."""
        last_error: Exception | None = None

        for attempt in range(MAX_LLM_RETRIES):
            try:
                return await self.llm_with_tools.ainvoke(messages)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                last_error = e
                error_str = str(e).lower()

                # Don't retry on auth errors or invalid requests
                if any(
                    keyword in error_str
                    for keyword in ("authentication", "invalid_api_key", "401", "403")
                ):
                    raise

                # Retry on transient errors (rate limit, server errors, timeouts)
                if attempt < MAX_LLM_RETRIES - 1:
                    wait = RETRY_BACKOFF_BASE ** (attempt + 1)
                    await self.think(
                        f"[LLM error: {e} — retrying in {wait}s (attempt {attempt + 2}/{MAX_LLM_RETRIES})]"
                    )
                    await asyncio.sleep(wait)

        raise last_error  # type: ignore[misc]

    # ── Text-to-tool fallback ────────────────────────────────────────────

    @staticmethod
    def _extract_file_writes_from_text(text: str) -> list[dict]:
        """Parse LLM text output for code blocks paired with file paths.

        When the LLM doesn't use structured tool calls, it often outputs
        something like:

            I'll modify `src/App.tsx`:
            ```tsx
            import React from 'react';
            ...
            ```

        This method extracts those (file_path, content) pairs so we can
        execute the writes ourselves.

        Returns list of {"path": str, "content": str}.
        """
        results: list[dict] = []

        # Find all fenced code blocks
        code_blocks = list(
            re.finditer(r"```(\w*)\s*\n(.*?)```", text, re.DOTALL)
        )

        for block in code_blocks:
            lang = block.group(1).strip().lower()
            content = block.group(2)

            # Skip JSON blocks (those are usually output summaries)
            if lang == "json":
                continue

            # Skip tiny blocks (likely not real file content)
            if len(content.strip()) < 20:
                continue

            file_path = None

            # ── Strategy 1: Look in the 500 chars BEFORE the code block ──
            pre_start = max(0, block.start() - 500)
            pre_text = text[pre_start : block.start()]

            # Patterns that identify a file path before a code block
            path_patterns = [
                # "File: src/App.tsx" or "file: `src/App.tsx`"
                r"(?:File|file|Filename|filename)\s*:\s*[`\"']?([a-zA-Z0-9_.\-/\\]+\.\w+)[`\"']?",
                # "Create/Modify/Update src/App.tsx"
                r"(?:Create|Modify|Update|Edit|Write|create|modify|update|edit|write)\s+[`\"']?([a-zA-Z0-9_.\-/\\]+\.\w+)[`\"']?",
                # "`src/App.tsx`:" or "`src/App.tsx`"
                r"`([a-zA-Z0-9_.\-/\\]+\.\w+)`\s*:?\s*$",
                # "**src/App.tsx**"
                r"\*\*([a-zA-Z0-9_.\-/\\]+\.\w+)\*\*",
                # "### src/App.tsx"
                r"###?\s+[`\"']?([a-zA-Z0-9_.\-/\\]+\.\w+)[`\"']?",
                # "I'll modify `src/App.tsx`"
                r"(?:I'll|I will|Let me|Going to|We need to)\s+\w+\s+[`\"']?([a-zA-Z0-9_.\-/\\]+\.\w+)[`\"']?",
                # Plain "src/App.tsx:" at end of line
                r"\n\s*([a-zA-Z0-9_.\-/\\]+\.\w+)\s*:?\s*$",
            ]

            for pattern in path_patterns:
                match = re.search(pattern, pre_text, re.MULTILINE)
                if match:
                    candidate = match.group(1).replace("\\", "/")
                    ext = candidate.rsplit(".", 1)[-1].lower() if "." in candidate else ""
                    if ext in CODE_EXTENSIONS:
                        file_path = candidate
                        break

            # ── Strategy 2: Check first line of code for path comment ──
            if not file_path:
                first_line = content.split("\n")[0].strip()
                comment_match = re.match(
                    r"^(?://|#|/\*|<!--)\s*([a-zA-Z0-9_.\-/\\]+\.\w+)",
                    first_line,
                )
                if comment_match:
                    candidate = comment_match.group(1).replace("\\", "/")
                    ext = candidate.rsplit(".", 1)[-1].lower() if "." in candidate else ""
                    if ext in CODE_EXTENSIONS:
                        file_path = candidate
                        # Remove the path comment from content
                        lines = content.split("\n")
                        content = "\n".join(lines[1:])

            # ── Strategy 3: Infer from language + known filenames ──
            if not file_path and lang:
                # Check if a recognizable filename appears anywhere in pre_text
                file_match = re.search(
                    r"([a-zA-Z0-9_.\-]+\.(?:" + "|".join(CODE_EXTENSIONS) + r"))",
                    pre_text,
                )
                if file_match:
                    candidate = file_match.group(1)
                    # Only use if it includes a directory path or the text mentions it prominently
                    if "/" in pre_text[max(0, file_match.start() - 20):file_match.end() + 20]:
                        # Try to get full path with directory
                        full_path_match = re.search(
                            r"([a-zA-Z0-9_.\-/\\]+/" + re.escape(candidate) + r")",
                            pre_text,
                        )
                        if full_path_match:
                            file_path = full_path_match.group(1).replace("\\", "/")
                        else:
                            file_path = candidate

            if file_path and content.strip():
                file_path = BaseAgent._normalize_relative_path(file_path)
                if file_path:
                    results.append({"path": file_path, "content": content.rstrip()})

        return results

    @staticmethod
    def _normalize_relative_path(path: str) -> str | None:
        """Turn an LLM-written path into a safe repo-relative path.

        Removes a leading "./" or "/" but keeps dotfiles intact
        (".github/workflows/ci.yml" stays as is). Returns None for paths that
        try to leave the repo with "..".
        """
        path = path.replace("\\", "/").strip()
        while path.startswith("./"):
            path = path[2:]
        path = path.lstrip("/")
        if not path or ".." in path.split("/"):
            return None
        return path

    # ── LLM agentic loop ───────────────────────────────────────────────

    async def _run_agent_loop(
        self,
        user_message: str,
        task_id: str | None = None,
        max_iterations: int = 25,
    ) -> str:
        """Run a tool-calling loop until the LLM produces a final text response.

        If the LLM doesn't emit structured tool calls but its text output
        contains code blocks with file paths, the agent automatically extracts
        and executes those as write_file operations (text-to-tool fallback).

        Returns the final text content from the LLM.
        """
        messages: list[Any] = [
            SystemMessage(content=self._build_system_prompt()),
            HumanMessage(content=user_message),
        ]

        for iteration in range(max_iterations):
            response: AIMessage = await self._invoke_llm_with_retry(messages)
            messages.append(response)

            # Log tool call status for debugging
            n_tool_calls = len(response.tool_calls) if response.tool_calls else 0
            content_len = len(response.content) if isinstance(response.content, str) else 0
            logger.info(
                f"[{self.agent_type}] iter={iteration} tool_calls={n_tool_calls} "
                f"content_len={content_len}"
            )

            # ── No structured tool calls — try text-to-tool fallback ──
            if not response.tool_calls:
                text = (
                    response.content
                    if isinstance(response.content, str)
                    else str(response.content)
                )

                if n_tool_calls == 0 and iteration == 0 and self.tools:
                    logger.warning(
                        f"[{self.agent_type}] LLM produced NO tool calls on first iteration "
                        f"despite having {len(self.tools)} tools available. "
                        f"Trying text-to-tool fallback..."
                    )

                # Check if the text describes file writes we can extract
                has_write_tool = "write_file" in self._tools_by_name
                file_writes: list[dict] = []
                if has_write_tool:
                    file_writes = self._extract_file_writes_from_text(text)
                    if not file_writes:
                        logger.info(
                            f"[{self.agent_type}] Named extraction found 0 files in text"
                        )

                if file_writes and iteration < 3:
                    # Execute the inferred file writes
                    logger.info(
                        f"[{self.agent_type}] Text fallback: found {len(file_writes)} "
                        f"file write(s) in LLM text output"
                    )

                    await self.think(text, task_id=task_id)

                    fallback_results: list[str] = []
                    for fw in file_writes:
                        tool_call_id = str(uuid.uuid4())
                        fpath = fw["path"]
                        fcontent = fw["content"]

                        logger.info(
                            f"[{self.agent_type}] Text fallback: writing {fpath} "
                            f"({len(fcontent)} chars)"
                        )

                        # Emit tool call events so frontend shows them
                        await self.emit_event(
                            "agent_tool_call",
                            data={
                                "tool_call_id": tool_call_id,
                                "tool_name": "write_file",
                                "tool_input": {"path": fpath, "content": f"({len(fcontent)} chars)"},
                            },
                            message=f"Writing {fpath} (text fallback)",
                            task_id=task_id,
                        )

                        # Actually execute the write
                        tool_output = await self._execute_tool(
                            "write_file",
                            {"path": fpath, "content": fcontent},
                        )

                        await self.emit_event(
                            "agent_tool_result",
                            data={
                                "tool_call_id": tool_call_id,
                                "tool_name": "write_file",
                                "tool_output": {"result": tool_output[:2000]},
                            },
                            message=f"write_file → {fpath}",
                            task_id=task_id,
                        )

                        fallback_results.append(f"{fpath}: {tool_output[:200]}")

                    # Feed results back to the LLM so it can produce the final JSON summary
                    results_text = "\n".join(fallback_results)
                    messages.append(
                        HumanMessage(
                            content=(
                                f"I executed the file writes you described. Results:\n"
                                f"{results_text}\n\n"
                                f"Now output your final JSON summary of what was changed."
                            )
                        )
                    )
                    # Continue the loop — LLM should now produce the summary
                    continue

                # No file writes to extract — return the text as final answer
                if text:
                    await self.think(text, task_id=task_id)
                return text

            # ── Process structured tool calls ──────────────────────────
            for tool_call in response.tool_calls:
                tool_name = tool_call["name"]
                tool_args = tool_call["args"]
                tool_call_id = tool_call.get("id", str(uuid.uuid4()))
                logger.info(f"[{self.agent_type}] Tool call: {tool_name}({list(tool_args.keys())})")

                # Emit BEFORE the call
                await self.emit_event(
                    "agent_tool_call",
                    data={
                        "tool_call_id": tool_call_id,
                        "tool_name": tool_name,
                        "tool_input": tool_args,
                    },
                    message=f"Calling {tool_name}",
                    task_id=task_id,
                )

                # Execute the tool with error handling
                tool_output = await self._execute_tool(tool_name, tool_args)

                # Truncate huge outputs to keep context manageable
                output_str = str(tool_output)
                if len(output_str) > 10_000:
                    output_str = output_str[:10_000] + "\n... (truncated)"

                # Emit AFTER the call
                await self.emit_event(
                    "agent_tool_result",
                    data={
                        "tool_call_id": tool_call_id,
                        "tool_name": tool_name,
                        "tool_output": {"result": output_str[:2000]},
                    },
                    message=f"{tool_name} returned",
                    task_id=task_id,
                )

                # Append the tool result to the conversation
                messages.append(
                    ToolMessage(
                        content=output_str,
                        tool_call_id=tool_call_id,
                    )
                )

            # Emit intermediate reasoning if the AI included text alongside tool calls
            if response.content:
                text = (
                    response.content
                    if isinstance(response.content, str)
                    else str(response.content)
                )
                if text.strip():
                    await self.think(text, task_id=task_id)

        return "Agent reached maximum iterations without completing."

    # ── Tool execution ──────────────────────────────────────────────────

    async def _execute_tool(self, tool_name: str, tool_args: dict) -> str:
        """Execute a single tool call with error handling.

        Returns the tool output as a string. On error, returns an informative
        error message so the LLM can adapt.
        """
        tool = self._tools_by_name.get(tool_name)
        if tool is None:
            return (
                f"Error: Unknown tool '{tool_name}'. "
                f"Available tools: {', '.join(self._tools_by_name.keys())}"
            )

        try:
            result = await tool.ainvoke(tool_args)
            return str(result)
        except FileNotFoundError as e:
            return f"Error: File not found — {e}. Check the file path and try again."
        except PermissionError as e:
            return f"Error: Permission denied — {e}. The path may be outside the project."
        except TimeoutError as e:
            return f"Error: Operation timed out — {e}. Try a simpler command."
        except asyncio.CancelledError:
            raise
        except Exception as e:
            return f"Error running {tool_name}: {type(e).__name__}: {e}"

    # ── JSON parsing helpers ────────────────────────────────────────────

    @staticmethod
    def _extract_json(text: str) -> dict:
        """Extract JSON from LLM output, with repair for common issues.

        Tries (in order):
        1. All fenced ```json ... ``` blocks — prefer the LAST one (final answer)
        2. Raw JSON objects — prefer the LAST one
        3. Repair common malformations (trailing commas, single quotes)
        """
        # 1. Try ALL fenced code blocks — last one is most likely the final answer
        fence_matches = list(re.finditer(r"```(?:json)?\s*\n?(.*?)```", text, re.DOTALL))
        for match in reversed(fence_matches):
            candidate = match.group(1).strip()
            parsed = BaseAgent._try_parse_json(candidate)
            if parsed is not None:
                return parsed

        # 2. Try to find ALL raw JSON objects — prefer the last valid one
        all_json_objects: list[str] = []
        i = 0
        while i < len(text):
            if text[i] == "{":
                depth = 0
                start = i
                for j in range(i, len(text)):
                    if text[j] == "{":
                        depth += 1
                    elif text[j] == "}":
                        depth -= 1
                    if depth == 0:
                        all_json_objects.append(text[start : j + 1])
                        i = j + 1
                        break
                else:
                    break
            else:
                i += 1

        for candidate in reversed(all_json_objects):
            parsed = BaseAgent._try_parse_json(candidate)
            if parsed is not None:
                return parsed

        raise ValueError(f"Could not parse JSON from LLM output:\n{text[:500]}")

    @staticmethod
    def _try_parse_json(text: str) -> dict | None:
        """Try to parse JSON, attempting repair if it fails."""
        # Direct parse
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        # Repair: remove trailing commas before } or ]
        repaired = re.sub(r",\s*([}\]])", r"\1", text)
        try:
            return json.loads(repaired)
        except json.JSONDecodeError:
            pass

        # Repair: replace single quotes with double quotes (naive)
        repaired = text.replace("'", '"')
        try:
            return json.loads(repaired)
        except json.JSONDecodeError:
            pass

        return None
