"""LLM provider factory — returns ChatOllama or ChatAnthropic based on config."""

from __future__ import annotations

from langchain_core.language_models.chat_models import BaseChatModel

from config import settings


def create_llm() -> BaseChatModel:
    """Return a LangChain chat model based on the LLM_PROVIDER setting.

    Both ChatOllama and ChatAnthropic implement BaseChatModel with
    .bind_tools() and .ainvoke(), so the rest of BaseAgent works identically.
    """
    if settings.LLM_PROVIDER == "ollama":
        from langchain_ollama import ChatOllama

        return ChatOllama(
            model=settings.OLLAMA_MODEL,
            base_url=settings.OLLAMA_BASE_URL,
            temperature=0,
            num_ctx=8192,
        )
    else:
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(
            model=settings.ANTHROPIC_MODEL,
            api_key=settings.ANTHROPIC_API_KEY,
            temperature=0,
            max_tokens=8192,
        )
