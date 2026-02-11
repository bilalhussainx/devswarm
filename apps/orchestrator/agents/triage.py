"""Triage Agent — fast event classifier using a small (7B) model.

Does NOT inherit BaseAgent. Makes one LLM call with structured output.
Target latency: 1-3 seconds.
"""

from __future__ import annotations

import json
import time
from typing import Literal

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from agents.base_agent import BaseAgent
from config import settings

TRIAGE_SYSTEM_PROMPT = """You are a fast triage classifier for a software development project.
Given an event (CI failure, GitHub issue, PR problem, or feature request), classify it.

You MUST respond with ONLY a valid JSON object. No explanation, no markdown, no extra text.

Response format:
{
  "decision": "auto_fix" | "needs_approval" | "skip" | "too_complex",
  "confidence": 0.0 to 1.0,
  "estimated_size": "small" | "medium" | "large",
  "category": "bug_fix" | "test_fix" | "config" | "dependency" | "feature" | "docs" | "other",
  "reasoning": "One sentence explaining your decision"
}

Decision rules:
- "auto_fix": Clear, isolated bug with an obvious fix. Import errors, typos, missing dependencies, simple test fixes, type mismatches. Confidence should be > 0.7.
- "needs_approval": The fix is doable but risky or involves business logic. Feature requests always get this. Medium confidence (0.4-0.7).
- "skip": Not actionable. Vague issues, questions, discussion topics, duplicates, or intentionally failing tests.
- "too_complex": Multi-file architectural changes, database migrations, security-critical code, auth changes. Anything that needs a senior developer.

Size estimates:
- "small": 1-2 files, < 30 lines changed
- "medium": 2-5 files, 30-100 lines changed
- "large": 5+ files or 100+ lines — usually means "too_complex"
"""


class TriageResult(BaseModel):
    decision: Literal["auto_fix", "needs_approval", "skip", "too_complex"]
    confidence: float = Field(ge=0.0, le=1.0)
    estimated_size: Literal["small", "medium", "large"]
    category: str
    reasoning: str


class TriageAgent:
    """Lightweight triage classifier using a small/fast model."""

    def __init__(self) -> None:
        self.llm = self._create_triage_llm()
        self.model_name = settings.TRIAGE_MODEL

    def _create_triage_llm(self):
        """Create a small/fast model for triage.

        Uses Ollama with the configured TRIAGE_MODEL (default: 7B).
        Falls back to the main LLM if Ollama is unavailable.
        """
        try:
            from langchain_ollama import ChatOllama

            return ChatOllama(
                model=settings.TRIAGE_MODEL,
                base_url=settings.OLLAMA_BASE_URL,
                temperature=0,
                num_ctx=4096,
            )
        except Exception:
            from llm.provider import create_llm

            self.model_name = (
                settings.OLLAMA_MODEL
                if settings.LLM_PROVIDER == "ollama"
                else settings.ANTHROPIC_MODEL
            )
            return create_llm()

    async def triage(self, event_summary: str) -> tuple[TriageResult, int]:
        """Classify an event. Returns (result, latency_ms)."""
        start = time.monotonic()

        messages = [
            SystemMessage(content=TRIAGE_SYSTEM_PROMPT),
            HumanMessage(content=event_summary),
        ]

        response = await self.llm.ainvoke(messages)
        latency_ms = int((time.monotonic() - start) * 1000)

        content = (
            response.content
            if isinstance(response.content, str)
            else str(response.content)
        )

        try:
            data = BaseAgent._extract_json(content)
            result = TriageResult(**data)
        except Exception:
            # If parsing fails, default to needs_approval
            result = TriageResult(
                decision="needs_approval",
                confidence=0.5,
                estimated_size="medium",
                category="other",
                reasoning=f"Could not parse triage response: {content[:200]}",
            )

        return result, latency_ms

    def build_event_summary(self, event_data: dict, repo_full_name: str) -> str:
        """Build a triage-ready summary from event data."""
        source = event_data.get("source", "unknown")
        event_type = event_data.get("event_type", "unknown")
        title = event_data.get("title", "No title")
        payload = event_data.get("payload", {})

        parts = [
            f"Repository: {repo_full_name}",
            f"Event Source: {source}",
            f"Event Type: {event_type}",
            f"Title: {title}",
        ]

        if event_data.get("external_url"):
            parts.append(f"URL: {event_data['external_url']}")

        # Add payload details based on source
        if isinstance(payload, dict):
            if source == "ci":
                if payload.get("log_excerpt"):
                    parts.append(f"\nCI Error Logs:\n{payload['log_excerpt'][:2000]}")
                if payload.get("workflow_name"):
                    parts.append(f"Workflow: {payload['workflow_name']}")
                if payload.get("branch"):
                    parts.append(f"Branch: {payload['branch']}")
            elif source == "issue":
                if payload.get("body"):
                    parts.append(f"\nIssue Body:\n{payload['body'][:2000]}")
                if payload.get("labels"):
                    parts.append(f"Labels: {', '.join(payload['labels'])}")
            elif source == "pr":
                if payload.get("body"):
                    parts.append(f"\nPR Body:\n{payload['body'][:2000]}")
        elif isinstance(payload, str):
            parts.append(f"\nDetails:\n{payload[:2000]}")

        return "\n".join(parts)
